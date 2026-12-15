import functools
import inspect
import logging
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from threading import Lock, Thread
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import case, distinct, func, or_, select
from sqlalchemy import true as sa_true

from job_radar.ai_directions import AI_DIRECTIONS
from job_radar.database import get_engine
from job_radar.normalize.skills import NON_TECHNICAL_TYPES, skill_type_label
from job_radar.schema import (
    daily_metrics,
    fx_rates,
    instruments,
    intraday_metrics,
    offer_contracts,
    offer_instruments,
    offer_languages,
    offers,
    runs,
    salaries,
    skills,
)

ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = Path(__file__).resolve().parent

app = FastAPI(title="job-radar terminal")
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
templates = Jinja2Templates(directory=WEB_DIR / "templates")
manual_update_lock = Lock()
manual_update = {"status": "idle", "error": None}
logger = logging.getLogger(__name__)

CACHE_VERSION_TTL_SECONDS = 60
response_cache: dict = {}
cache_state = {"version": None, "checked_at": 0.0, "warmed": None}
cache_lock = Lock()


def _cache_enabled() -> bool:
    return get_engine().dialect.name != "sqlite"


def _read_data_version():
    with get_engine().connect() as connection:
        return (
            connection.execute(select(func.max(runs.c.id))).scalar(),
            connection.execute(select(func.max(intraday_metrics.c.ts))).scalar(),
        )


def _data_version(force: bool = False):
    now = time.monotonic()
    with cache_lock:
        fresh = now - cache_state["checked_at"] < CACHE_VERSION_TTL_SECONDS
        if fresh and not force:
            return cache_state["version"]
    version = _read_data_version()
    with cache_lock:
        if version != cache_state["version"]:
            response_cache.clear()
        cache_state["version"] = version
        cache_state["checked_at"] = now
    return version


def _cached(function):
    signature = inspect.signature(function)

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        if not _cache_enabled():
            return function(*args, **kwargs)
        bound = signature.bind_partial(*args, **kwargs)
        key = (function.__name__, tuple(sorted(bound.arguments.items())))
        version = _data_version()
        with cache_lock:
            hit = response_cache.get(key)
        if hit is not None and hit[0] == version:
            return hit[1]
        result = function(*args, **kwargs)
        with cache_lock:
            response_cache[key] = (version, result)
        return result

    return wrapper


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _asset_version() -> str:
    static_dir = WEB_DIR / "static"
    return str(
        max(
            int(path.stat().st_mtime)
            for path in (static_dir / "app.css", static_dir / "terminal.js")
        )
    )


@app.get("/", response_class=HTMLResponse)
def terminal(request: Request):
    response = templates.TemplateResponse(
        request, "terminal.html", {"asset_version": _asset_version()}
    )
    response.headers["Cache-Control"] = "no-cache"
    return response


def _run_manual_update() -> None:
    succeeded = False
    try:
        from job_radar.cli import collect

        collect(force=True, quick=True)
        succeeded = True
    finally:
        with manual_update_lock:
            manual_update.update(
                status="completed" if succeeded else "failed",
                error=None
                if succeeded
                else "Сбор не завершился. Подробности доступны в журнале сервера.",
            )


@app.post("/api/manual-update", status_code=202)
def start_manual_update(background_tasks: BackgroundTasks):
    with manual_update_lock:
        if manual_update["status"] == "running":
            return dict(manual_update)
        manual_update.update(status="running", error=None)
        background_tasks.add_task(_run_manual_update)
        return dict(manual_update)


@app.get("/api/manual-update")
def manual_update_status():
    with manual_update_lock:
        return dict(manual_update)


def _skill_panel_column(category, skill_type):
    return case(
        (
            or_(
                category.in_(["language", "duty"]),
                skill_type.in_(["language", "spoken_language"]),
            ),
            None,
        ),
        (or_(category == "soft", skill_type == "management"), "soft"),
        (skill_type.in_(sorted(NON_TECHNICAL_TYPES)), None),
        else_="technical",
    )


def _skill_breakdown(connection, representative_ids, total: int, limit: int = 20):
    base = (
        select(
            skills.c.offer_id,
            skills.c.skill,
            skills.c.kind,
            skills.c.skill_type,
            _skill_panel_column(skills.c.category, skills.c.skill_type).label("panel"),
        )
        .where(skills.c.offer_id.in_(representative_ids))
        .subquery()
    )
    offers_count = func.count(distinct(base.c.offer_id))
    required_count = func.count(
        distinct(case((base.c.kind == "required", base.c.offer_id)))
    )
    panels = {}
    for panel in ("technical", "soft"):
        rows = connection.execute(
            select(
                base.c.skill,
                func.min(base.c.skill_type).label("skill_type"),
                offers_count.label("count"),
                required_count.label("required"),
            )
            .where(base.c.panel == panel)
            .group_by(base.c.skill)
            .order_by(offers_count.desc(), base.c.skill)
            .limit(limit)
        ).mappings()
        panels[panel] = [
            {
                "skill": row["skill"],
                "type": row["skill_type"],
                "type_label": skill_type_label(row["skill_type"]),
                "count": row["count"],
                "required": row["required"],
                "nice": row["count"] - row["required"],
                "share": row["count"] * 100 / total if total else 0.0,
            }
            for row in rows
        ]
    per_offer = (
        connection.execute(
            select(func.count(distinct(base.c.skill)))
            .where(base.c.panel == "technical", base.c.kind == "required")
            .group_by(base.c.offer_id)
        )
        .scalars()
        .all()
    )
    counts = list(per_offer) + [0] * max(0, total - len(per_offer))
    return panels, _tech_skill_stats(counts)


NEW_OFFERS_WINDOW_DAYS = 7


def _new_offers_7d(unique_rows, history_start, today: date) -> dict:
    window_start = today - timedelta(days=NEW_OFFERS_WINDOW_DAYS - 1)
    ready_on = (
        history_start + timedelta(days=NEW_OFFERS_WINDOW_DAYS)
        if history_start is not None
        else None
    )
    ready = ready_on is not None and today >= ready_on
    return {
        "value": sum(row["first_seen"] >= window_start for row in unique_rows)
        if ready
        else None,
        "history_start": history_start.isoformat() if history_start else None,
        "ready_on": ready_on.isoformat() if ready_on else None,
    }


def _contract_group(contracts: set[str]) -> str:
    if not contracts:
        return "unknown"
    if "any" in contracts or {"b2b", "uop"} <= contracts:
        return "b2b_or_uop"
    if contracts == {"b2b"}:
        return "b2b"
    if contracts == {"uop"}:
        return "uop"
    return "other"


def _tech_skill_stats(counts: list[int]) -> dict:
    if not counts:
        return {"offers": 0, "median": None, "mean": None}
    return {
        "offers": len(counts),
        "median": median(counts),
        "mean": sum(counts) / len(counts),
    }


def _metric_value(connection, ticker: str, metric: str, segment: str):
    row = connection.execute(
        select(daily_metrics.c.value, daily_metrics.c.n)
        .where(
            daily_metrics.c.instrument_id == ticker,
            daily_metrics.c.metric == metric,
            daily_metrics.c.segment == segment,
            daily_metrics.c.date == date.today(),
        )
        .limit(1)
    ).first()
    return {"value": row.value, "n": row.n} if row else None


@app.get("/api/terminal")
@_cached
def terminal_data(
    metric: str = "active",
    segment: str = "all",
    period: int = Query(default=60, ge=1, le=365),
):
    today = date.today()
    start = today - timedelta(days=period - 1)
    with get_engine().connect() as connection:
        instrument_rows = (
            connection.execute(
                select(instruments)
                .where(instruments.c.visible.is_(True))
                .order_by(instruments.c.position)
            )
            .mappings()
            .all()
        )
        summaries = []
        histories = {}
        for instrument in instrument_rows:
            ticker = instrument["ticker"]
            values = (
                connection.execute(
                    select(
                        daily_metrics.c.date, daily_metrics.c.value, daily_metrics.c.n
                    )
                    .where(
                        daily_metrics.c.instrument_id == instrument["id"],
                        daily_metrics.c.metric == metric,
                        daily_metrics.c.segment == segment,
                        daily_metrics.c.date >= start,
                        daily_metrics.c.date <= today,
                    )
                    .order_by(daily_metrics.c.date)
                )
                .mappings()
                .all()
            )
            values = [dict(row) for row in values]
            histories[ticker] = values
            latest = values[-1] if values else None
            previous = values[-2] if len(values) > 1 else None
            delta = (
                latest["value"] - previous["value"]
                if latest is not None and previous is not None
                else None
            )
            change_pct = (
                delta / previous["value"] * 100
                if delta is not None and previous["value"]
                else None
            )
            summaries.append(
                {
                    "ticker": ticker,
                    "name": instrument["name"],
                    "section": instrument["section"],
                    "color": instrument["color"],
                    "value": latest["value"] if latest else None,
                    "n": latest["n"] if latest else None,
                    "delta": delta,
                    "change_pct": change_pct,
                }
            )
        latest_run = (
            connection.execute(
                select(runs.c.started_at, runs.c.offers_count)
                .where(runs.c.source == "justjoin", runs.c.status == "ok")
                .order_by(runs.c.id.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
    return {
        "metric": metric,
        "segment": segment,
        "period": period,
        "instruments": summaries,
        "histories": histories,
        "latest_run": dict(latest_run) if latest_run else None,
    }


@app.get("/api/instrument/{ticker}")
@_cached
def instrument_detail(ticker: str):
    today = date.today()
    with get_engine().connect() as connection:
        instrument = (
            connection.execute(
                select(instruments).where(instruments.c.ticker == ticker)
            )
            .mappings()
            .first()
        )
        if instrument is None:
            raise HTTPException(status_code=404, detail="Instrument not found")
        open_ids = select(offers.c.id).where(
            offers.c.id.in_(
                select(offer_instruments.c.offer_id).where(
                    offer_instruments.c.instrument_id == instrument["id"]
                )
            ),
            offers.c.closed_at.is_(None),
        )
        offer_rows = [
            dict(row)
            for row in connection.execute(
                select(
                    offers.c.id,
                    offers.c.dedupe_key,
                    offers.c.company,
                    offers.c.company_type,
                    offers.c.seniority,
                    offers.c.work_mode,
                    offers.c.category,
                    offers.c.first_seen,
                ).where(offers.c.id.in_(open_ids))
            ).mappings()
        ]
        unique = {}
        for row in sorted(offer_rows, key=lambda item: item["id"]):
            unique.setdefault(row["dedupe_key"], row)
        unique_rows = list(unique.values())
        total = len(unique_rows)
        unique_ids = [row["id"] for row in unique_rows]
        unique_id_set = set(unique_ids)
        salary_rows = [
            row
            for row in (
                connection.execute(
                    select(salaries).where(salaries.c.offer_id.in_(open_ids))
                )
                .mappings()
                .all()
                if unique_ids
                else []
            )
            if row["offer_id"] in unique_id_set
        ]
        salary_values = Counter()
        for salary in salary_rows:
            salary_values[salary["offer_id"]] += 1

        matrix = {}
        for level in ("junior", "mid", "senior", "lead"):
            matrix[level] = {}
            for metric, contract, gross_net, value_col, max_col in (
                ("b2b_month", "b2b", "net_plus_vat", "min_pln_month", "max_pln_month"),
                ("b2b_hour", "b2b", "net_plus_vat", "min_pln_hour", "max_pln_hour"),
                ("uop_month", "uop", "gross", "min_pln_month", "max_pln_month"),
            ):
                values = []
                selected_ids = {
                    row["id"] for row in unique_rows if row["seniority"] == level
                }
                for salary in salary_rows:
                    if (
                        salary["offer_id"] in selected_ids
                        and salary["contract"] == contract
                        and salary["gross_net"] == gross_net
                    ):
                        low, high = salary[value_col], salary[max_col]
                        if low is not None and high is not None:
                            values.append((low + high) / 2)
                metric_record = connection.execute(
                    select(
                        daily_metrics.c.value,
                        daily_metrics.c.n,
                    ).where(
                        daily_metrics.c.instrument_id == ticker,
                        daily_metrics.c.metric
                        == {
                            "b2b_month": "salary_b2b_month",
                            "b2b_hour": "salary_b2b_hour",
                            "uop_month": "salary_uop_month",
                        }[metric],
                        daily_metrics.c.segment == level,
                        daily_metrics.c.date == today,
                    )
                ).first()
                matrix[level][metric] = (
                    {
                        "median": metric_record.value,
                        "n": metric_record.n,
                    }
                    if metric_record
                    else {"median": None, "n": 0}
                )

        unique_by_id = {row["id"]: row for row in unique_rows}
        representative_ids = (
            select(func.min(offers.c.id))
            .where(offers.c.id.in_(open_ids))
            .group_by(offers.c.dedupe_key)
        )
        skills_by_panel, tech_skill_stats = _skill_breakdown(
            connection, representative_ids, total
        )

        language_rows = [
            row
            for row in (
                connection.execute(
                    select(
                        offer_languages.c.offer_id,
                        offer_languages.c.language,
                        offer_languages.c.level,
                    ).where(offer_languages.c.offer_id.in_(open_ids))
                )
                .mappings()
                .all()
                if unique_ids
                else []
            )
            if row["offer_id"] in unique_id_set
        ]
        level_by_language_offer = {}
        for row in language_rows:
            dedupe_key = unique_by_id[row["offer_id"]]["dedupe_key"]
            level_by_language_offer.setdefault(
                (row["language"], dedupe_key), row["level"]
            )
        language_levels = Counter()
        for (language, _), level in level_by_language_offer.items():
            language_levels[(language, level)] += 1
        language_counts = Counter(language for language, _ in level_by_language_offer)
        languages = []
        for language, count in language_counts.most_common():
            levels = [
                {
                    "level": level,
                    "count": level_count,
                    "share": level_count * 100 / total if total else 0.0,
                }
                for (language_name, level), level_count in language_levels.items()
                if language_name == language
            ]
            levels.sort(key=lambda item: item["level"])
            languages.append(
                {
                    "language": language,
                    "share": count * 100 / total if total else 0.0,
                    "count": count,
                    "levels": levels,
                }
            )
        contract_counts = Counter()
        type_counts = Counter()
        mode_counts = Counter()
        level_counts = Counter()
        companies = {}
        history_start = connection.execute(
            select(func.min(offers.c.first_seen))
        ).scalar()
        new_offers_7d = _new_offers_7d(unique_rows, history_start, today)
        for row in unique_rows:
            level_counts[row["seniority"]] += 1
            type_counts[row["company_type"]] += 1
            mode_counts[row["work_mode"]] += 1
            company = companies.setdefault(
                row["company"], {"count": 0, "salary_count": 0}
            )
            company["count"] += 1
            company["salary_count"] += int(bool(salary_values[row["id"]]))
        contracts_by_key = {row["dedupe_key"]: set() for row in unique_rows}
        for row in (
            connection.execute(
                select(offer_contracts).where(offer_contracts.c.offer_id.in_(open_ids))
            )
            .mappings()
            .all()
            if unique_ids
            else []
        ):
            if row["offer_id"] in unique_id_set:
                contracts_by_key[unique_by_id[row["offer_id"]]["dedupe_key"]].add(
                    row["contract"]
                )
        for salary in salary_rows:
            if salary["contract"] != "unknown":
                contracts_by_key[unique_by_id[salary["offer_id"]]["dedupe_key"]].add(
                    salary["contract"]
                )
        for contracts in contracts_by_key.values():
            contract_counts[_contract_group(contracts)] += 1

        card_metrics = {}
        for metric in ("active", "ads", "salary_disclosed_share"):
            item = connection.execute(
                select(daily_metrics.c.value, daily_metrics.c.n).where(
                    daily_metrics.c.instrument_id == ticker,
                    daily_metrics.c.metric == metric,
                    daily_metrics.c.segment == "all",
                    daily_metrics.c.date == today,
                )
            ).first()
            card_metrics[metric] = {"value": item.value, "n": item.n} if item else None
        card_metrics["new_7d"] = new_offers_7d

    def shares(counter):
        return [
            {"name": name or "unknown", "share": count * 100 / total if total else 0}
            for name, count in counter.most_common()
        ]

    top_companies = sorted(
        [
            {
                "name": company,
                "count": data["count"],
                "salary_share": (
                    data["salary_count"] * 100 / data["count"] if data["count"] else 0
                ),
            }
            for company, data in companies.items()
        ],
        key=lambda item: (-item["count"], item["name"]),
    )[:10]
    return {
        "ticker": ticker,
        "name": instrument["name"],
        "total": total,
        "metrics": card_metrics,
        "salary_medians": matrix,
        "technical_skills": skills_by_panel["technical"],
        "soft_skills": skills_by_panel["soft"],
        "tech_skill_stats": tech_skill_stats,
        "languages": languages,
        "shares": {
            "contracts": shares(contract_counts),
            "company_types": shares(type_counts),
            "work_modes": shares(mode_counts),
            "levels": shares(level_counts),
        },
        "top_companies": top_companies,
    }


@app.get("/api/ai/directions")
@_cached
def ai_direction_history(period: int = Query(default=90, ge=1, le=365)):
    today = date.today()
    start = today - timedelta(days=period - 1)
    segments = [f"direction:{direction}" for direction in AI_DIRECTIONS]
    with get_engine().connect() as connection:
        instrument = connection.execute(
            select(instruments.c.id).where(instruments.c.ticker == "AI")
        ).first()
        if instrument is None:
            raise HTTPException(status_code=404, detail="AI instrument not found")
        run_start = datetime.combine(
            start - timedelta(days=1), datetime.min.time(), timezone.utc
        )
        run_end = datetime.combine(
            today + timedelta(days=2), datetime.min.time(), timezone.utc
        )
        run_rows = (
            connection.execute(
                select(runs.c.started_at)
                .where(
                    runs.c.source == "justjoin",
                    runs.c.status == "ok",
                    runs.c.started_at >= run_start,
                    runs.c.started_at < run_end,
                )
                .order_by(runs.c.started_at)
            )
            .scalars()
            .all()
        )
        run_timestamps_by_date = {}
        for started_at in run_rows:
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)
            local_started_at = started_at.astimezone()
            if start <= local_started_at.date() <= today:
                run_timestamps_by_date[local_started_at.date()] = (
                    local_started_at.timestamp()
                )
        history = {segment: {} for segment in segments}
        daily_rows = (
            connection.execute(
                select(
                    daily_metrics.c.segment,
                    daily_metrics.c.date,
                    daily_metrics.c.value,
                    daily_metrics.c.n,
                )
                .where(
                    daily_metrics.c.instrument_id == instrument.id,
                    daily_metrics.c.metric == "active",
                    daily_metrics.c.segment.in_(segments),
                    daily_metrics.c.date >= start,
                    daily_metrics.c.date <= today,
                )
                .order_by(daily_metrics.c.date)
            )
            .mappings()
            .all()
        )
        for row in daily_rows:
            timestamp = run_timestamps_by_date.get(row["date"])
            if timestamp is not None:
                history[row["segment"]][timestamp] = {
                    "value": row["value"],
                    "n": row["n"],
                }
        hourly_rows = (
            connection.execute(
                select(
                    intraday_metrics.c.segment,
                    intraday_metrics.c.ts,
                    intraday_metrics.c.value,
                    intraday_metrics.c.n,
                )
                .where(
                    intraday_metrics.c.instrument_id == instrument.id,
                    intraday_metrics.c.metric == "active",
                    intraday_metrics.c.segment.in_(segments),
                    intraday_metrics.c.ts
                    >= datetime.combine(start, datetime.min.time(), timezone.utc),
                )
                .order_by(intraday_metrics.c.ts)
            )
            .mappings()
            .all()
        )
        for row in hourly_rows:
            timestamp = row["ts"]
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            epoch = timestamp.timestamp()
            history[row["segment"]][epoch] = {
                "value": row["value"],
                "n": row["n"],
            }
    return {
        "ticker": "AI",
        "period": period,
        "directions": [
            {
                "id": direction,
                "name": definition["label"],
                "points": [
                    {
                        "ts": timestamp,
                        "value": point["value"],
                        "n": point["n"],
                    }
                    for timestamp, point in sorted(
                        history[f"direction:{direction}"].items()
                    )
                ],
            }
            for direction, definition in AI_DIRECTIONS.items()
        ],
    }


SALARY_MEDIAN_METRICS = ("salary_b2b_month", "salary_b2b_hour", "salary_uop_month")
SALARY_SEGMENTS = ("all", "junior", "mid", "senior", "lead")
MARKET_TIMEZONE = ZoneInfo("Europe/Warsaw")
CANDLE_TIMEFRAMES = {"1h": 1, "4h": 4, "1d": 24, "1w": 168}
MIN_TIMELINE_SLOTS = 24


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _bucket_start(value: datetime, timeframe: str) -> datetime:
    local = _as_utc(value).astimezone(MARKET_TIMEZONE)
    if timeframe == "1h":
        start = local.replace(minute=0, second=0, microsecond=0)
    elif timeframe == "4h":
        start = local.replace(
            hour=local.hour // 4 * 4, minute=0, second=0, microsecond=0
        )
    else:
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        if timeframe == "1w":
            start -= timedelta(days=start.weekday())
    return start.replace(tzinfo=None)


def _bucket_epoch(value: datetime, timeframe: str) -> int:
    return int(
        _bucket_start(value, timeframe).replace(tzinfo=MARKET_TIMEZONE).timestamp()
    )


def _next_bucket(start: datetime, timeframe: str) -> datetime:
    return start + timedelta(hours=CANDLE_TIMEFRAMES[timeframe])


def _candle_timeline(start: datetime, end: datetime, timeframe: str) -> list[int]:
    slot_hours = CANDLE_TIMEFRAMES[timeframe]
    earliest = end - timedelta(hours=slot_hours * MIN_TIMELINE_SLOTS)
    cursor = _bucket_start(min(start, earliest), timeframe)
    last = _bucket_start(end, timeframe)
    timeline = []
    while cursor <= last:
        timeline.append(int(cursor.replace(tzinfo=MARKET_TIMEZONE).timestamp()))
        cursor = _next_bucket(cursor, timeframe)
    return timeline


@app.get("/api/candles")
@_cached
def candle_data(
    ticker: str,
    metric: str = "active",
    segment: str = "all",
    timeframe: str = "1d",
    period: int = Query(default=30, ge=1, le=365),
):
    if timeframe not in CANDLE_TIMEFRAMES:
        raise HTTPException(status_code=422, detail="Invalid timeframe")
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=period)
    spark_start = now - timedelta(hours=CANDLE_TIMEFRAMES[timeframe] * 25)
    with get_engine().connect() as connection:
        selected = connection.execute(
            select(instruments.c.id, instruments.c.ticker).where(
                instruments.c.ticker == ticker
            )
        ).first()
        if selected is None:
            raise HTTPException(status_code=404, detail="Instrument not found")
        instrument_rows = connection.execute(
            select(instruments.c.id, instruments.c.ticker)
        ).all()
        selected_rows = (
            connection.execute(
                select(
                    intraday_metrics.c.ts,
                    intraday_metrics.c.value,
                    intraday_metrics.c.n,
                )
                .where(
                    intraday_metrics.c.instrument_id == selected.id,
                    intraday_metrics.c.metric == metric,
                    intraday_metrics.c.segment == segment,
                    intraday_metrics.c.ts >= start,
                    (intraday_metrics.c.n > 0)
                    if metric in SALARY_MEDIAN_METRICS
                    else sa_true(),
                )
                .order_by(intraday_metrics.c.ts)
            )
            .mappings()
            .all()
        )
        salary_rows = (
            connection.execute(
                select(
                    intraday_metrics.c.ts,
                    intraday_metrics.c.segment,
                    intraday_metrics.c.value,
                    intraday_metrics.c.n,
                )
                .where(
                    intraday_metrics.c.instrument_id == selected.id,
                    intraday_metrics.c.metric == "salary_b2b_month",
                    intraday_metrics.c.segment.in_(SALARY_SEGMENTS),
                    intraday_metrics.c.ts >= start,
                    intraday_metrics.c.n > 0,
                )
                .order_by(intraday_metrics.c.ts)
            )
            .mappings()
            .all()
        )
        volume_rows = (
            connection.execute(
                select(
                    intraday_metrics.c.ts,
                    intraday_metrics.c.metric,
                    intraday_metrics.c.value,
                ).where(
                    intraday_metrics.c.instrument_id == selected.id,
                    intraday_metrics.c.metric.in_(("new", "closed")),
                    intraday_metrics.c.segment == "all",
                    intraday_metrics.c.ts >= start,
                )
            )
            .mappings()
            .all()
        )
        spark_rows = (
            connection.execute(
                select(
                    intraday_metrics.c.ts,
                    intraday_metrics.c.instrument_id,
                    intraday_metrics.c.value,
                )
                .where(
                    intraday_metrics.c.instrument_id.in_(
                        [row.id for row in instrument_rows]
                    ),
                    intraday_metrics.c.metric == metric,
                    intraday_metrics.c.segment == segment,
                    intraday_metrics.c.ts >= spark_start,
                )
                .order_by(intraday_metrics.c.ts)
            )
            .mappings()
            .all()
        )
        approx_rows = (
            connection.execute(
                select(daily_metrics.c.date, daily_metrics.c.value)
                .where(
                    daily_metrics.c.instrument_id == ticker,
                    daily_metrics.c.metric == "new_published_approx",
                    daily_metrics.c.segment == "all",
                    daily_metrics.c.date >= now.date() - timedelta(days=60),
                )
                .order_by(daily_metrics.c.date)
            )
            .mappings()
            .all()
        )
        first_collection = connection.execute(
            select(func.min(intraday_metrics.c.ts))
        ).scalar()
        latest_by_ticker = {}
        latest_ts = (
            select(
                intraday_metrics.c.instrument_id,
                func.max(intraday_metrics.c.ts).label("latest_ts"),
            )
            .group_by(intraday_metrics.c.instrument_id)
            .subquery()
        )
        latest_rows = (
            connection.execute(
                select(
                    intraday_metrics.c.instrument_id,
                    intraday_metrics.c.metric,
                    intraday_metrics.c.segment,
                    intraday_metrics.c.value,
                    intraday_metrics.c.n,
                )
                .join(
                    latest_ts,
                    (intraday_metrics.c.instrument_id == latest_ts.c.instrument_id)
                    & (intraday_metrics.c.ts == latest_ts.c.latest_ts),
                )
                .where(
                    intraday_metrics.c.metric.not_in(SALARY_MEDIAN_METRICS)
                    | (intraday_metrics.c.n > 0)
                )
            )
            .mappings()
            .all()
        )
        latest_rate_dates = (
            select(
                fx_rates.c.currency,
                func.max(fx_rates.c.date).label("latest_date"),
            )
            .where(fx_rates.c.date <= now.date())
            .group_by(fx_rates.c.currency)
            .subquery()
        )
        rate_rows = connection.execute(
            select(fx_rates.c.currency, fx_rates.c.rate_pln).join(
                latest_rate_dates,
                (fx_rates.c.currency == latest_rate_dates.c.currency)
                & (fx_rates.c.date == latest_rate_dates.c.latest_date),
            )
        ).all()
        ids_to_ticker = {row.id: row.ticker for row in instrument_rows}
        for row in latest_rows:
            latest_by_ticker.setdefault(
                ids_to_ticker[row["instrument_id"]], {}
            ).setdefault(row["metric"], {})[row["segment"]] = {
                "value": row["value"],
                "n": row["n"],
            }

    salary_closes = {segment: {} for segment in SALARY_SEGMENTS}
    for row in salary_rows:
        bucket = _bucket_epoch(row["ts"], timeframe)
        salary_closes[row["segment"]][bucket] = {
            "value": float(row["value"]),
            "n": int(row["n"]),
        }
    salary_changes = {}
    for salary_segment, closes in salary_closes.items():
        ordered = [closes[key] for key in sorted(closes)]
        current = ordered[-1] if ordered else None
        previous = ordered[-2] if len(ordered) > 1 else None
        delta = (
            current["value"] - previous["value"]
            if current is not None and previous is not None
            else None
        )
        salary_changes[salary_segment] = {
            "current": current["value"] if current else None,
            "n": current["n"] if current else 0,
            "previous": previous["value"] if previous else None,
            "delta": delta,
            "change_pct": (
                delta * 100 / previous["value"]
                if delta is not None and previous["value"]
                else None
            ),
        }

    candles_by_bucket = {}
    for row in selected_rows:
        bucket = _bucket_epoch(row["ts"], timeframe)
        candle = candles_by_bucket.get(bucket)
        value = float(row["value"])
        if candle is None:
            candles_by_bucket[bucket] = {
                "time": bucket,
                "open": value,
                "high": value,
                "low": value,
                "close": value,
                "n": int(row["n"]),
                "new": 0,
                "closed": 0,
            }
        else:
            candle["high"] = max(candle["high"], value)
            candle["low"] = min(candle["low"], value)
            candle["close"] = value
            candle["n"] = int(row["n"])

    previous_close = None
    for key in sorted(candles_by_bucket):
        candle = candles_by_bucket[key]
        if previous_close is not None:
            candle["open"] = previous_close
            candle["high"] = max(candle["high"], previous_close)
            candle["low"] = min(candle["low"], previous_close)
        previous_close = candle["close"]

    for row in volume_rows:
        if first_collection is not None and row["ts"] == first_collection:
            continue
        bucket = _bucket_epoch(row["ts"], timeframe)
        candle = candles_by_bucket.get(bucket)
        if candle is not None:
            candle[row["metric"]] = candle.get(row["metric"], 0) + int(row["value"])

    ids_to_ticker = {row.id: row.ticker for row in instrument_rows}
    sparks_by_ticker = {}
    for row in spark_rows:
        bucket = _bucket_epoch(row["ts"], timeframe)
        sparks_by_ticker.setdefault(ids_to_ticker[row["instrument_id"]], {})[bucket] = (
            float(row["value"])
        )
    sparklines = {
        key: [
            {"time": bucket, "value": value}
            for bucket, value in sorted(values.items())[-24:]
        ]
        for key, values in sparks_by_ticker.items()
    }
    return {
        "ticker": ticker,
        "metric": metric,
        "segment": segment,
        "timeframe": timeframe,
        "candles": [candles_by_bucket[key] for key in sorted(candles_by_bucket)],
        "timeline": _candle_timeline(start, now, timeframe),
        "first_observation": (
            int(_as_utc(selected_rows[0]["ts"]).timestamp()) if selected_rows else None
        ),
        "observations": len(selected_rows),
        "sparklines": sparklines,
        "latest_by_ticker": latest_by_ticker,
        "exchange_rates": {
            "PLN": 1.0,
            **{currency: float(rate) for currency, rate in rate_rows},
        },
        "salary_changes": salary_changes,
        "approx_history": [
            {
                "time": int(
                    datetime.combine(
                        row["date"], datetime.min.time(), MARKET_TIMEZONE
                    ).timestamp()
                ),
                "value": row["value"],
            }
            for row in approx_rows
        ],
    }


WARM_TERMINAL_METRICS = (
    "active",
    "ads",
    "salary_b2b_month",
    "salary_disclosed_share",
    "junior_share",
    "remote_share",
)


def _warm_cache_once() -> None:
    version = _data_version(force=True)
    with cache_lock:
        if cache_state["warmed"] == version:
            return
    with get_engine().connect() as connection:
        tickers = (
            connection.execute(
                select(instruments.c.ticker)
                .where(instruments.c.visible.is_(True))
                .order_by(instruments.c.position)
            )
            .scalars()
            .all()
        )
    for metric in WARM_TERMINAL_METRICS:
        segment = "mid" if metric == "salary_b2b_month" else "all"
        terminal_data(metric=metric, segment=segment, period=60)
    for metric, segment in (("active", "all"), ("salary_b2b_month", "all")):
        terminal_data(metric=metric, segment=segment, period=30)
    ai_direction_history(period=30)
    for ticker in tickers:
        instrument_detail(ticker=ticker)
        candle_data(
            ticker=ticker, metric="active", segment="all", timeframe="1h", period=30
        )
    with cache_lock:
        cache_state["warmed"] = version


def _warm_cache_forever() -> None:
    while True:
        try:
            _warm_cache_once()
        except Exception:
            logger.exception("Cache warm-up failed")
        time.sleep(CACHE_VERSION_TTL_SECONDS)


@app.on_event("startup")
def start_cache_warmer() -> None:
    if _cache_enabled():
        Thread(target=_warm_cache_forever, name="cache-warmer", daemon=True).start()
