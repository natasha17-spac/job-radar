import datetime
import hashlib
import json
import os
import re
import time
import webbrowser
from datetime import date
from pathlib import Path

import typer
from sqlalchemy import bindparam, delete, exists, func, insert, select, update

from job_radar.config import get_settings
from job_radar.database import get_engine
from job_radar.intraday import record_intraday_metrics, refresh_instrument_links
from job_radar.models import RawOffer
from job_radar.normalize.company_type import classify_company
from job_radar.normalize.contract import normalize_contract
from job_radar.normalize.dedupe import dedupe_key
from job_radar.normalize.fx import rate_to_pln
from job_radar.normalize.location import normalize_location
from job_radar.normalize.salary import salary_to_monthly
from job_radar.normalize.seniority import normalize_seniority
from job_radar.normalize.skills import classify_skill, normalize_skill
from job_radar.schema import (
    events,
    offer_contracts,
    offer_languages,
    offer_locations,
    runs,
)
from job_radar.schema import offers as offers_table
from job_radar.schema import salaries as salaries_table
from job_radar.schema import skills as skills_table
from job_radar.sources.justjoin import JustJoinSource

app = typer.Typer(add_completion=False)
schedule_app = typer.Typer(help="Manage the LaunchAgent schedule.")
app.add_typer(schedule_app, name="schedule")


@app.command()
def init() -> None:
    """Create the database schema and load initial configuration."""
    from job_radar.initialize import initialize

    tables = initialize()
    from job_radar.schema import instruments

    with get_engine().connect() as connection:
        instrument_count = connection.scalar(
            select(func.count()).select_from(instruments)
        )
    typer.echo(f"Initialized {len(tables)} tables: {', '.join(tables)}")
    typer.echo(f"Loaded {instrument_count} instruments.")


def _amount(entry: dict, bound: str) -> float | None:
    value = entry.get(f"{bound}PerUnit")
    if value is None:
        value = entry.get(bound)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"Invalid JustJoin salary amount: {value!r}") from exc


def _normalized_salaries(
    offer: RawOffer, connection, rate_date: date, rate_cache: dict | None = None
) -> list[dict]:
    originals = [
        entry
        for entry in offer.salaries
        if entry.get("currencySource") in (None, "original")
    ]
    priced = [
        entry
        for entry in originals
        if _amount(entry, "from") is not None or _amount(entry, "to") is not None
    ]
    if not priced:
        return []

    salaries = []
    for entry in priced:
        contract = normalize_contract(str(entry.get("type") or ""))
        period = str(entry.get("unit") or "month").lower()
        currency = str(entry.get("currency") or "PLN").upper()
        raw_min = _amount(entry, "from")
        raw_max = _amount(entry, "to")
        if rate_cache is None:
            currency_rate = rate_to_pln(connection, currency, rate_date)
        else:
            if currency not in rate_cache:
                rate_cache[currency] = rate_to_pln(connection, currency, rate_date)
            currency_rate = rate_cache[currency]
        min_month, min_hour = (
            salary_to_monthly(raw_min, period, currency, currency_rate)
            if raw_min is not None
            else (None, None)
        )
        max_month, max_hour = (
            salary_to_monthly(raw_max, period, currency, currency_rate)
            if raw_max is not None
            else (None, None)
        )
        gross = entry.get("gross")
        if gross is True:
            gross_net = "gross"
        elif gross is False:
            gross_net = "net_plus_vat" if contract == "b2b" else "net"
        elif contract == "b2b":
            gross_net = "net_plus_vat"
        elif contract == "uop":
            gross_net = "gross"
        else:
            gross_net = "unknown"
        salaries.append(
            {
                "contract": (
                    "any"
                    if len(
                        {
                            normalize_contract(str(item.get("type") or ""))
                            for item in offer.salaries
                            if normalize_contract(str(item.get("type") or ""))
                            not in {"unknown", "any"}
                        }
                    )
                    > 1
                    and len(priced) == 1
                    else contract
                ),
                "min_raw": raw_min,
                "max_raw": raw_max,
                "currency": currency,
                "period": period,
                "gross_net": gross_net,
                "min_pln_month": min_month,
                "max_pln_month": max_month,
                "min_pln_hour": min_hour,
                "max_pln_hour": max_hour,
            }
        )
    return salaries


def _normalized_locations(offer: RawOffer) -> list[dict]:
    source_locations = offer.locations or ([{"city": offer.city}] if offer.city else [])
    locations = []
    seen = set()
    for location in source_locations:
        city = str(location.get("city") or offer.city or "").strip()
        if not city and offer.work_mode.lower() == "remote":
            city = "Remote"
        normalized = normalize_location(
            city or "unknown",
            str(location["country"]) if location.get("country") else None,
            _amount(location, "latitude"),
            _amount(location, "longitude"),
        )
        key = (normalized["city"], normalized["country"])
        if key not in seen:
            locations.append(normalized)
            seen.add(key)
    return locations


def _normalized_languages(offer: RawOffer) -> list[dict]:
    language_names = {
        "en": "english",
        "eng": "english",
        "english": "english",
        "pl": "polish",
        "pol": "polish",
        "polish": "polish",
        "de": "german",
        "ger": "german",
        "german": "german",
        "cs": "czech",
        "czech": "czech",
        "uk": "ukrainian",
        "ukrainian": "ukrainian",
        "fr": "french",
        "french": "french",
        "es": "spanish",
        "spanish": "spanish",
        "pt": "portuguese",
        "portuguese": "portuguese",
        "it": "italian",
        "italian": "italian",
        "nl": "dutch",
        "dutch": "dutch",
        "sv": "swedish",
        "swedish": "swedish",
        "no": "norwegian",
        "norwegian": "norwegian",
        "da": "danish",
        "danish": "danish",
        "fi": "finnish",
        "finnish": "finnish",
        "ru": "russian",
        "russian": "russian",
        "ro": "romanian",
        "romanian": "romanian",
        "tr": "turkish",
        "turkish": "turkish",
        "bg": "bulgarian",
        "bulgarian": "bulgarian",
        "he": "hebrew",
        "hebrew": "hebrew",
        "ja": "japanese",
        "japanese": "japanese",
        "ko": "korean",
        "korean": "korean",
        "zh": "chinese",
        "chinese": "chinese",
    }
    languages = []
    seen = {}
    for language in offer.languages:
        source_code = str(language.get("code") or "").strip().casefold()
        if not source_code:
            continue
        name = language_names.get(source_code, source_code)
        level = str(language.get("level") or "unknown").upper()
        if name in seen:
            current = languages[seen[name]]
            if current["level"] == "UNKNOWN" and level != "UNKNOWN":
                current["level"] = level
            continue
        seen[name] = len(languages)
        languages.append({"language": name, "level": level, "required": True})
    return languages


def _skill_category(skill: dict) -> str:
    group = str(skill.get("group") or "").strip().casefold().replace("-", "_")
    if not group:
        return "technical"
    if group in {"tech_skills", "tech_tools"}:
        return "technical"
    if "soft" in group or "human" in group:
        return "soft"
    if group == "languages":
        return "language"
    if "dut" in group:
        return "duty"
    return "other"


def _normalized_skills(offer: RawOffer) -> list[dict]:
    skills = []
    seen = set()
    for skill in offer.skills:
        raw_skill = str(skill["name"]).strip()
        kind = skill["kind"]
        normalized = normalize_skill(raw_skill)
        category = _skill_category(skill)
        key = (normalized, kind)
        if raw_skill and key not in seen:
            skills.append(
                {
                    "skill": normalized,
                    "raw_skill": raw_skill,
                    "kind": kind,
                    "category": category,
                    "skill_type": classify_skill(normalized),
                    "level": (
                        str(skill["level"]) if skill.get("level") is not None else None
                    ),
                }
            )
            seen.add(key)
    return skills


def _normalized_contracts(offer: RawOffer) -> list[str]:
    contracts = {
        normalize_contract(str(entry.get("type") or ""))
        for entry in offer.salaries
        if entry.get("currencySource") in (None, "original")
    }
    contracts.discard("unknown")
    return sorted(contracts)


def _sync_contracts(connection, offers_by_id: dict[str, RawOffer]) -> None:
    desired = {
        offer_id: set(_normalized_contracts(offer))
        for offer_id, offer in offers_by_id.items()
    }
    stored: dict[str, set[str]] = {offer_id: set() for offer_id in desired}
    for chunk in _chunks(desired):
        for offer_id, contract in connection.execute(
            select(offer_contracts.c.offer_id, offer_contracts.c.contract).where(
                offer_contracts.c.offer_id.in_(chunk)
            )
        ):
            stored[offer_id].add(contract)
    changed = [
        offer_id for offer_id in desired if desired[offer_id] != stored[offer_id]
    ]
    for chunk in _chunks(changed):
        connection.execute(
            delete(offer_contracts).where(offer_contracts.c.offer_id.in_(chunk))
        )
    rows = [
        {"offer_id": offer_id, "contract": contract}
        for offer_id in changed
        for contract in sorted(desired[offer_id])
    ]
    for chunk in _chunks(rows):
        connection.execute(insert(offer_contracts), chunk)


def _normalize_offer(
    offer: RawOffer, connection, rate_date: date, rate_cache: dict | None = None
) -> dict:
    salaries = _normalized_salaries(offer, connection, rate_date, rate_cache)
    skills = _normalized_skills(offer)
    first_salary = next(
        (
            salary
            for salary in salaries
            if salary["min_pln_month"] is not None
            or salary["max_pln_month"] is not None
        ),
        None,
    )
    salary_key = (
        (first_salary["min_pln_month"] or 0, first_salary["max_pln_month"] or 0)
        if first_salary
        else None
    )
    return {
        "company_type": classify_company(offer.company, offer.description),
        "seniority": normalize_seniority(offer.seniority, offer.title),
        "work_mode": offer.work_mode.lower(),
        "language_of_ad": offer.language_of_ad,
        "locations": _normalized_locations(offer),
        "languages": _normalized_languages(offer),
        "salaries": salaries,
        "contracts": _normalized_contracts(offer),
        "skills": skills,
        "dedupe_key": dedupe_key(offer.company, offer.title, salary_key),
    }


BATCH_SIZE = 2000


def _chunks(items, size: int = BATCH_SIZE):
    items = list(items)
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _offer_values(offer: RawOffer, normalized: dict, today: date) -> dict:
    return {
        "id": f"{offer.source}:{offer.external_id}",
        "source": offer.source,
        "url": offer.url,
        "title": offer.title,
        "company": offer.company,
        "company_type": normalized["company_type"],
        "seniority": normalized["seniority"],
        "work_mode": normalized["work_mode"],
        "ad_language": normalized["language_of_ad"],
        "category": offer.category,
        "description_hash": (
            hashlib.sha256(offer.description.encode("utf-8")).hexdigest()
            if offer.description
            else None
        ),
        "first_seen": today,
        "last_seen": today,
        "published_at": offer.published_at,
        "closed_at": None,
        "missed_runs": 0,
        "first_missed_at": None,
        "dedupe_key": normalized["dedupe_key"],
    }


def _store_offers(connection, offers: list[RawOffer], today: date) -> set[str]:
    by_id = {f"{offer.source}:{offer.external_id}": offer for offer in offers}
    if not by_id:
        return set()
    existing = {}
    for chunk in _chunks(by_id):
        for row in connection.execute(
            select(
                offers_table.c.id,
                offers_table.c.closed_at,
                offers_table.c.missed_runs,
            ).where(offers_table.c.id.in_(chunk))
        ).mappings():
            existing[row["id"]] = row
    reopened = {
        offer_id
        for offer_id, row in existing.items()
        if row["closed_at"] is not None or row["missed_runs"] > 0
    }

    rate_cache: dict = {}
    new_rows, updated_rows = [], []
    children = {
        offer_locations: [],
        salaries_table: [],
        skills_table: [],
        offer_languages: [],
        offer_contracts: [],
    }
    for offer_id, offer in by_id.items():
        normalized = _normalize_offer(offer, connection, today, rate_cache)
        values = _offer_values(offer, normalized, today)
        if offer_id in existing:
            values.pop("first_seen")
            values["offer_key"] = values.pop("id")
            updated_rows.append(values)
        else:
            new_rows.append(values)
        children[offer_locations].extend(
            {
                "offer_id": offer_id,
                "city": location["city"],
                "country": location["country"],
                "is_poland": bool(location["is_poland"]),
            }
            for location in normalized["locations"]
        )
        children[salaries_table].extend(
            {"offer_id": offer_id, **salary} for salary in normalized["salaries"]
        )
        children[skills_table].extend(
            {"offer_id": offer_id, **skill} for skill in normalized["skills"]
        )
        children[offer_languages].extend(
            {"offer_id": offer_id, **language} for language in normalized["languages"]
        )
        children[offer_contracts].extend(
            {"offer_id": offer_id, "contract": contract}
            for contract in normalized["contracts"]
        )

    for chunk in _chunks(new_rows):
        connection.execute(insert(offers_table), chunk)
    if updated_rows:
        statement = update(offers_table).where(
            offers_table.c.id == bindparam("offer_key")
        )
        for chunk in _chunks(updated_rows):
            connection.execute(statement, chunk)
    for table, rows in children.items():
        for chunk in _chunks(by_id):
            connection.execute(delete(table).where(table.c.offer_id.in_(chunk)))
        for chunk in _chunks(rows):
            connection.execute(insert(table), chunk)
    _insert_reopened_events(connection, reopened, today)
    return reopened


def _store_offer(connection, offer: RawOffer, today: date) -> tuple[str, bool]:
    offer_id = f"{offer.source}:{offer.external_id}"
    return offer_id, offer_id in _store_offers(connection, [offer], today)


def _insert_reopened_events(connection, offer_ids: set[str], today: date) -> None:
    rows = [
        {
            "date": today,
            "instrument_id": None,
            "kind": "offer_reopened",
            "text": f"Reopened {offer_id}",
            "payload_json": json.dumps({"offer_id": offer_id}),
        }
        for offer_id in sorted(offer_ids)
    ]
    for chunk in _chunks(rows):
        connection.execute(insert(events), chunk)


def _mark_missing(connection, missing_rows, today: date, close_after: int) -> set[str]:
    groups: dict[tuple, list[str]] = {}
    closed_ids = set()
    for row in missing_rows:
        missed_runs = row["missed_runs"] + 1
        first_missed_at = row["first_missed_at"] or today
        closed_at = first_missed_at if missed_runs >= close_after else None
        groups.setdefault((missed_runs, first_missed_at, closed_at), []).append(
            row["id"]
        )
        if closed_at is not None:
            closed_ids.add(row["id"])
    for (missed_runs, first_missed_at, closed_at), ids in groups.items():
        for chunk in _chunks(ids):
            connection.execute(
                update(offers_table)
                .where(offers_table.c.id.in_(chunk))
                .values(
                    missed_runs=missed_runs,
                    first_missed_at=first_missed_at,
                    closed_at=closed_at,
                )
            )
    return closed_ids


@app.command()
def collect(
    force: bool = typer.Option(False, "--force"),
    quick: bool = typer.Option(False, "--quick"),
    skip_if_recent: int = typer.Option(
        0,
        "--skip-if-recent",
        min=0,
        help="Skip when a successful collection started within this many minutes.",
    ),
) -> None:
    """Collect offers from configured sources."""
    from job_radar.initialize import initialize

    initialize()
    engine = get_engine()
    today = date.today()
    if skip_if_recent:
        threshold = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
            minutes=skip_if_recent
        )
        with engine.connect() as connection:
            recent = connection.execute(
                select(runs.c.started_at)
                .where(
                    runs.c.source == JustJoinSource.name,
                    runs.c.status.in_(("ok", "suspicious")),
                    runs.c.started_at >= threshold,
                )
                .limit(1)
            ).first()
        if recent:
            typer.echo(
                f"Collected successfully within the last {skip_if_recent} minutes; skipping."
            )
            return
    if not force and not quick:
        with engine.connect() as connection:
            prior = connection.execute(
                select(runs.c.id)
                .where(
                    runs.c.source == JustJoinSource.name,
                    runs.c.status.in_(("ok", "suspicious")),
                    runs.c.trigger != "quick",
                    runs.c.started_at
                    >= datetime.datetime.combine(today, datetime.time.min),
                )
                .limit(1)
            ).first()
        if prior:
            typer.echo("Already collected successfully today; use --force to repeat.")
            return

    started = datetime.datetime.now(datetime.timezone.utc)
    source = JustJoinSource()
    try:
        offers = source.fetch()
    except Exception as exc:
        with engine.begin() as connection:
            connection.execute(
                insert(runs).values(
                    source=source.name,
                    started_at=started,
                    finished_at=datetime.datetime.now(datetime.timezone.utc),
                    trigger=get_settings().job_radar_trigger,
                    offers_count=0,
                    status="failed",
                    error=str(exc),
                )
            )
        typer.echo(f"Collection failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    if quick:
        _collect_quick(engine, source, offers, started)
        return

    with engine.begin() as connection:
        previous_run = connection.execute(
            select(runs.c.offers_count)
            .where(runs.c.source == source.name, runs.c.status == "ok")
            .order_by(runs.c.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        suspicious = bool(
            previous_run is not None and len(offers) <= previous_run * 0.6
        )
        run_status = "suspicious" if suspicious else "ok"
        connection.execute(
            insert(runs).values(
                source=source.name,
                started_at=started,
                finished_at=datetime.datetime.now(datetime.timezone.utc),
                trigger=get_settings().job_radar_trigger,
                offers_count=len(offers),
                status=run_status,
                error=(
                    f"Offer count dropped from {previous_run} to {len(offers)}"
                    if suspicious
                    else None
                ),
            )
        )
        if suspicious:
            typer.echo(
                f"Suspicious collection: {len(offers)} offers "
                f"(previous successful run: {previous_run}); no records closed."
            )
            return

        seen_ids = {f"{offer.source}:{offer.external_id}" for offer in offers}
        reopened_count = len(_store_offers(connection, offers, today))

        if seen_ids:
            missing = select(
                offers_table.c.id,
                offers_table.c.missed_runs,
                offers_table.c.first_missed_at,
            ).where(
                offers_table.c.source == source.name,
                offers_table.c.closed_at.is_(None),
                offers_table.c.id.not_in(seen_ids),
            )
            missing_rows = connection.execute(missing).mappings().all()
            closed_count = len(
                _mark_missing(connection, missing_rows, today, close_after=2)
            )
        else:
            closed_count = 0
        from job_radar.metrics import recompute_daily_metrics

        metric_count = recompute_daily_metrics(connection, today)
    typer.echo(
        f"Collected {len(offers)} offers from JustJoin "
        f"({closed_count} closed, {reopened_count} reopened); "
        f"updated {metric_count} daily metrics."
    )


def _reclassify_stored_skills(connection) -> int:
    rows = connection.execute(select(skills_table)).mappings().all()
    rebuilt = {}
    for row in rows:
        normalized = normalize_skill(row["raw_skill"] or row["skill"])
        key = (row["offer_id"], normalized, row["kind"])
        rebuilt.setdefault(
            key,
            {
                "offer_id": row["offer_id"],
                "skill": normalized,
                "kind": row["kind"],
                "raw_skill": row["raw_skill"],
                "level": row["level"],
                "category": row["category"],
                "skill_type": classify_skill(normalized),
            },
        )
    connection.execute(delete(skills_table))
    values = list(rebuilt.values())
    for start in range(0, len(values), 5000):
        connection.execute(insert(skills_table), values[start : start + 5000])
    return len(values)


@app.command()
def recompute() -> None:
    """Reclassify skills, re-link open offers and rebuild today's daily metrics."""
    from job_radar.initialize import initialize
    from job_radar.metrics import recompute_daily_metrics

    initialize()
    with get_engine().begin() as connection:
        skill_count = _reclassify_stored_skills(connection)
        metric_count = recompute_daily_metrics(connection, date.today())
    typer.echo(
        f"Reclassified {skill_count} skills; recomputed {metric_count} daily metrics."
    )


def _collect_quick(engine, source, collected, started) -> None:
    timestamp = datetime.datetime.now(datetime.timezone.utc)
    today = date.today()
    with engine.begin() as connection:
        previous_run = connection.execute(
            select(runs.c.offers_count)
            .where(runs.c.source == source.name, runs.c.status == "ok")
            .order_by(runs.c.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        suspicious = bool(
            previous_run is not None and len(collected) <= previous_run * 0.6
        )
        connection.execute(
            insert(runs).values(
                source=source.name,
                started_at=started,
                finished_at=timestamp,
                trigger="quick",
                offers_count=len(collected),
                status="suspicious" if suspicious else "ok",
                error=(
                    f"Offer count dropped from {previous_run} to {len(collected)}"
                    if suspicious
                    else None
                ),
            )
        )
        if suspicious:
            typer.echo(
                f"Suspicious quick collection: {len(collected)} offers "
                f"(previous successful run: {previous_run}); no records updated."
            )
            return

        collected_ids = {f"{offer.source}:{offer.external_id}" for offer in collected}
        existing_rows = (
            connection.execute(
                select(
                    offers_table.c.id,
                    offers_table.c.closed_at,
                    offers_table.c.missed_runs,
                    offers_table.c.category,
                ).where(offers_table.c.id.in_(collected_ids))
            )
            .mappings()
            .all()
            if collected_ids
            else []
        )
        existing_by_id = {row["id"]: row for row in existing_rows}
        new_offers = [
            offer
            for offer in collected
            if f"{offer.source}:{offer.external_id}" not in existing_by_id
        ]
        new_ids = {f"{offer.source}:{offer.external_id}" for offer in new_offers}
        _store_offers(connection, new_offers, today)
        seen_offers = {
            f"{offer.source}:{offer.external_id}": offer
            for offer in collected
            if f"{offer.source}:{offer.external_id}" in existing_by_id
        }
        reopened_ids = {
            offer_id
            for offer_id in seen_offers
            if existing_by_id[offer_id]["closed_at"] is not None
            or existing_by_id[offer_id]["missed_runs"] > 0
        }
        _insert_reopened_events(connection, reopened_ids, today)
        by_category: dict[str, list[str]] = {}
        for offer_id, offer in seen_offers.items():
            by_category.setdefault(offer.category, []).append(offer_id)
        for category, ids in by_category.items():
            for chunk in _chunks(ids):
                connection.execute(
                    update(offers_table)
                    .where(offers_table.c.id.in_(chunk))
                    .values(
                        last_seen=today,
                        closed_at=None,
                        missed_runs=0,
                        first_missed_at=None,
                        category=category,
                    )
                )
        _sync_contracts(connection, seen_offers)

        missing_rows = (
            connection.execute(
                select(
                    offers_table.c.id,
                    offers_table.c.missed_runs,
                    offers_table.c.first_missed_at,
                ).where(
                    offers_table.c.source == source.name,
                    offers_table.c.closed_at.is_(None),
                    offers_table.c.id.not_in(collected_ids),
                )
            )
            .mappings()
            .all()
        )
        closed_ids = _mark_missing(connection, missing_rows, today, close_after=3)

        # Only offers whose matching inputs changed need relinking: brand-new
        # offers and offers whose category changed. Relinking every collected
        # offer each hour re-reads all offers/skills from the database.
        category_changed_ids = {
            offer_id
            for offer_id, offer in seen_offers.items()
            if existing_by_id[offer_id]["category"] != offer.category
        }
        refresh_instrument_links(connection, new_ids | category_changed_ids)
        metric_count = record_intraday_metrics(
            connection, timestamp, new_ids, closed_ids
        )
        from job_radar.metrics import recompute_daily_metrics

        # Links were just refreshed above for changed offers; do not delete
        # and re-insert links for every open offer again in the same run.
        daily_count = recompute_daily_metrics(connection, today, relink=False)
    typer.echo(
        f"Quick collection at {timestamp.isoformat()}: {len(collected)} offers "
        f"({len(new_ids)} new, {len(closed_ids)} closed, "
        f"{len(reopened_ids)} reopened); wrote {metric_count} intraday metrics, "
        f"updated {daily_count} daily metrics."
    )


@app.command()
def watch(every: int = typer.Option(60, "--every", min=1)) -> None:
    """Run quick collection repeatedly, waiting between completed cycles."""
    typer.echo(
        f"Watching JustJoin with a {every}-second interval. Press Ctrl+C to stop."
    )
    while True:
        try:
            collect(force=True, quick=True)
        except typer.Exit as exc:
            typer.echo(
                f"Quick collection failed (exit {exc.exit_code}); retrying after interval.",
                err=True,
            )
        time.sleep(every)


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the local web panel."""
    webbrowser.open(f"http://{host}:{port}")
    os.execvp(
        "uvicorn",
        ["uvicorn", "job_radar.web.app:app", "--host", host, "--port", str(port)],
    )


@app.command()
def report(view: str = "default", days: int = 7, out: str | None = None) -> None:
    """Export an autonomous HTML report."""
    from job_radar.initialize import initialize

    initialize()
    root = Path(__file__).resolve().parents[2]
    output_dir = Path(out).expanduser() if out else root / "reports"
    output_dir.mkdir(parents=True, exist_ok=True)
    end = date.today()
    start = end - __import__("datetime").timedelta(days=days - 1)
    with get_engine().connect() as connection:
        rows = (
            connection.execute(
                select(
                    offers_table.c.title,
                    offers_table.c.company,
                    offers_table.c.url,
                    offers_table.c.seniority,
                    offers_table.c.first_seen,
                )
                .where(offers_table.c.closed_at.is_(None))
                .order_by(offers_table.c.first_seen.desc())
            )
            .mappings()
            .all()
        )
    chart_js = (root / "src/job_radar/web/static/vendor/chart.umd.min.js").read_text()
    data = json.dumps(
        [
            {
                **dict(row),
                "first_seen": row["first_seen"].isoformat(),
            }
            for row in rows
        ],
        ensure_ascii=False,
    )
    safe_view = re.sub(r"[^a-zA-Z0-9_-]+", "-", view)
    output = (
        output_dir / f"job-radar_{safe_view}_{start.isoformat()}_{end.isoformat()}.html"
    )
    output.write_text(
        f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>job-radar report</title>
<style>body{{font-family:sans-serif;margin:24px}}table{{border-collapse:collapse;width:100%}}th,td{{padding:8px;border-bottom:1px solid #ddd}}@media(prefers-color-scheme:dark){{body{{background:#111;color:#eee}}}}</style>
<h1>job-radar: {view}</h1><p>Период: {start.isoformat()} — {end.isoformat()}</p>
<canvas id="chart" height="120"></canvas><table><thead><tr><th>Вакансия</th><th>Компания</th><th>Уровень</th></tr></thead>
<tbody id="rows"></tbody></table><script>{chart_js}</script><script>
const data={data};document.querySelector("#rows").innerHTML=data.map(r=>'<tr><td><a href="'+r.url+'" target="_blank">'+r.title+'</a></td><td>'+r.company+'</td><td>'+r.seniority+'</td></tr>').join("");
new Chart(document.querySelector("#chart"),{{type:"bar",data:{{labels:["Активные объявления"],datasets:[{{label:"Вакансии",data:[data.length],backgroundColor:"#6750a4"}}]}}}});
</script></html>""",
        encoding="utf-8",
    )
    typer.echo(str(output))


@app.command()
def desktop_link() -> None:
    """Create a Desktop symlink to reports."""
    project_root = Path(__file__).resolve().parents[2]
    target = project_root / "reports"
    target.mkdir(parents=True, exist_ok=True)
    link = Path.home() / "Desktop" / "job-radar-reports"
    link.unlink(missing_ok=True)
    link.symlink_to(target, target_is_directory=True)
    typer.echo(str(link))


@app.command()
def status() -> None:
    """Show the latest collection runs."""
    from job_radar.initialize import initialize

    initialize()
    with get_engine().connect() as connection:
        rows = (
            connection.execute(
                select(
                    runs.c.source,
                    runs.c.started_at,
                    runs.c.finished_at,
                    runs.c.offers_count,
                    runs.c.status,
                    runs.c.error,
                )
                .order_by(runs.c.id.desc())
                .limit(20)
            )
            .mappings()
            .all()
        )
    if not rows:
        typer.echo("No collection runs.")
        return
    for row in rows:
        typer.echo(
            f"{row['started_at']} {row['source']} "
            f"{row['offers_count']} offers {row['status']}"
            f"{' — ' + row['error'] if row['error'] else ''}"
        )


@app.command()
def quality() -> None:
    """Report JustJoin field coverage and normalization summaries."""
    from job_radar.initialize import initialize

    initialize()
    source_filter = offers_table.c.source == JustJoinSource.name
    active_filter = offers_table.c.closed_at.is_(None)
    population = (source_filter, active_filter)
    with get_engine().connect() as connection:
        total = (
            connection.scalar(
                select(func.count()).select_from(offers_table).where(*population)
            )
            or 0
        )
        checks = {
            "salary": exists(
                select(1).where(salaries_table.c.offer_id == offers_table.c.id)
            ),
            "skills": exists(
                select(1).where(skills_table.c.offer_id == offers_table.c.id)
            ),
            "level": offers_table.c.seniority != "unknown",
            "city": exists(
                select(1).where(
                    offer_locations.c.offer_id == offers_table.c.id,
                    offer_locations.c.city.not_in(("", "unknown", "Remote")),
                )
            ),
            "contract": exists(
                select(1).where(
                    salaries_table.c.offer_id == offers_table.c.id,
                    salaries_table.c.contract != "unknown",
                )
            ),
            "language": exists(
                select(1).where(offer_languages.c.offer_id == offers_table.c.id)
            ),
            "company_type": offers_table.c.company_type != "unknown",
        }
        typer.echo(f"JustJoin active offers: {total}")
        typer.echo("Field coverage:")
        for field, check in checks.items():
            count = (
                connection.scalar(
                    select(func.count())
                    .select_from(offers_table)
                    .where(*population, check)
                )
                or 0
            )
            percentage = count * 100 / total if total else 0
            typer.echo(f"  {field}: {count}/{total} ({percentage:.1f}%)")

        false_locations = (
            connection.scalar(
                select(func.count(func.distinct(offer_locations.c.offer_id)))
                .select_from(
                    offer_locations.join(
                        offers_table, offers_table.c.id == offer_locations.c.offer_id
                    )
                )
                .where(*population, offer_locations.c.is_poland.is_(False))
            )
            or 0
        )
        typer.echo(f"Vacancies with is_poland=false: {false_locations}")

        company_rows = (
            connection.execute(
                select(
                    offers_table.c.company,
                    offers_table.c.company_type,
                    func.count().label("count"),
                )
                .where(*population)
                .group_by(offers_table.c.company, offers_table.c.company_type)
                .order_by(func.count().desc())
                .limit(10)
            )
            .mappings()
            .all()
        )
        typer.echo("Top 10 companies:")
        for row in company_rows:
            typer.echo(f"  {row['company']}: {row['count']} ({row['company_type']})")

        language_rows = (
            connection.execute(
                select(offer_languages.c.language, func.count().label("count"))
                .select_from(
                    offer_languages.join(
                        offers_table, offers_table.c.id == offer_languages.c.offer_id
                    )
                )
                .where(*population)
                .group_by(offer_languages.c.language)
                .order_by(func.count().desc())
            )
            .mappings()
            .all()
        )
        typer.echo("Languages:")
        for row in language_rows:
            typer.echo(f"  {row['language']}: {row['count']}")


@app.command()
def inspect(sample: int = typer.Option(10, "--sample", min=1, max=100)) -> None:
    """Show random normalized JustJoin offers for data-quality review."""
    from job_radar.initialize import initialize

    initialize()
    with get_engine().connect() as connection:
        samples = (
            connection.execute(
                select(offers_table)
                .where(
                    offers_table.c.source == JustJoinSource.name,
                    offers_table.c.closed_at.is_(None),
                )
                .order_by(func.random())
                .limit(sample)
            )
            .mappings()
            .all()
        )
        for offer in samples:
            locations = (
                connection.execute(
                    select(offer_locations)
                    .where(offer_locations.c.offer_id == offer["id"])
                    .order_by(offer_locations.c.city)
                )
                .mappings()
                .all()
            )
            salary_rows = (
                connection.execute(
                    select(salaries_table)
                    .where(salaries_table.c.offer_id == offer["id"])
                    .order_by(
                        salaries_table.c.contract,
                        salaries_table.c.period,
                        salaries_table.c.gross_net,
                    )
                )
                .mappings()
                .all()
            )
            skill_rows = (
                connection.execute(
                    select(skills_table)
                    .where(skills_table.c.offer_id == offer["id"])
                    .order_by(skills_table.c.kind, skills_table.c.skill)
                    .limit(5)
                )
                .mappings()
                .all()
            )
            language_rows = (
                connection.execute(
                    select(offer_languages)
                    .where(offer_languages.c.offer_id == offer["id"])
                    .order_by(offer_languages.c.language)
                )
                .mappings()
                .all()
            )
            cities = (
                ", ".join(
                    f"{item['city']} (PL={bool(item['is_poland'])})"
                    for item in locations
                )
                or "unknown"
            )
            typer.echo(
                f"{offer['title']} | {offer['company']} | {cities} | "
                f"{offer['seniority']} | {offer['company_type']}"
            )
            typer.echo(f"  {offer['url']}")
            for salary in salary_rows:
                typer.echo(
                    "  salary: "
                    f"{salary['contract']} {salary['gross_net']} "
                    f"{salary['min_pln_month'] or '?'}–{salary['max_pln_month'] or '?'} "
                    "PLN/month, "
                    f"{salary['min_pln_hour'] or '?'}–{salary['max_pln_hour'] or '?'} "
                    "PLN/hour"
                )
            typer.echo(
                "  skills: "
                + ", ".join(
                    f"{skill['skill']} ({skill['kind']})" for skill in skill_rows
                )
            )
            typer.echo(
                "  languages: "
                + (
                    ", ".join(
                        f"{language['language']} {language['level']}"
                        for language in language_rows
                    )
                    or "not specified"
                )
            )


@app.command()
@schedule_app.command("install")
def schedule_install(time: str = typer.Option("18:00", "--time")) -> None:
    """Install a LaunchAgent that runs collection daily."""
    project_root = Path(__file__).resolve().parents[2]
    python = project_root / ".venv/bin/python"
    hour, minute = (int(part) for part in time.split(":"))
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.job-radar.daily</string>
<key>ProgramArguments</key><array><string>{python}</string><string>-m</string><string>job_radar.cli</string><string>collect</string></array>
<key>WorkingDirectory</key><string>{project_root}</string>
<key>StartCalendarInterval</key><dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>{minute}</integer></dict>
<key>StandardOutPath</key><string>{project_root}/logs/collect.log</string>
<key>StandardErrorPath</key><string>{project_root}/logs/collect.log</string>
</dict></plist>"""
    launch_agents = Path.home() / "Library/LaunchAgents"
    launch_agents.mkdir(parents=True, exist_ok=True)
    path = launch_agents / "com.job-radar.daily.plist"
    path.write_text(plist)
    import subprocess

    subprocess.run(["launchctl", "unload", str(path)], check=False)
    subprocess.run(["launchctl", "load", str(path)], check=True)
    typer.echo(str(path))


@schedule_app.command("uninstall")
def schedule_uninstall() -> None:
    path = Path.home() / "Library/LaunchAgents/com.job-radar.daily.plist"
    if path.exists():
        import subprocess

        subprocess.run(["launchctl", "unload", str(path)], check=False)
        path.unlink()
    typer.echo("Schedule removed.")


@schedule_app.command("status")
def schedule_status() -> None:
    path = Path.home() / "Library/LaunchAgents/com.job-radar.daily.plist"
    typer.echo("installed" if path.exists() else "not installed")


if __name__ == "__main__":
    app()
