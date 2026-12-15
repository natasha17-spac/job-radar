import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from typer.testing import CliRunner

from job_radar.cli import app
from job_radar.config import get_settings
from job_radar.database import get_engine
from job_radar.initialize import initialize
from job_radar.models import RawOffer
from job_radar.normalize.fx import rate_to_pln
from job_radar.schema import (
    daily_metrics,
    events,
    fx_rates,
    intraday_metrics,
    offer_contracts,
    offers,
    runs,
    salaries,
    skills,
)
from job_radar.sources.justjoin import JustJoinSource


@pytest.fixture
def database(tmp_path, monkeypatch):
    database_path = tmp_path / "jobs.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    get_engine.cache_clear()
    initialize()
    engine = get_engine()
    yield engine
    engine.dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def _offer(external_id: str, salary: tuple[int, int] | None = None) -> RawOffer:
    salaries_data = []
    if salary:
        salaries_data = [
            {
                "type": "b2b",
                "from": salary[0],
                "to": salary[1],
                "currency": "PLN",
                "currencySource": "original",
                "unit": "month",
                "gross": False,
            }
        ]
    return RawOffer(
        external_id=external_id,
        source="justjoin",
        url=f"https://justjoin.it/job-offer/{external_id}",
        title="Python Developer",
        company="Example",
        seniority="senior",
        work_mode="remote",
        locations=[{"city": "Warszawa"}],
        salaries=salaries_data,
        skills=[
            {"name": "Python", "kind": "required"},
            {"name": "REST APIs", "kind": "nice"},
        ],
    )


def test_collect_closes_after_two_misses_and_reopens(database, monkeypatch) -> None:
    batches = [
        [_offer("one", (20000, 25000)), _offer("two")],
        [_offer("one", (20000, 25000)), _offer("three")],
        [_offer("one", (20000, 25000)), _offer("three")],
        [_offer("one", (20000, 25000)), _offer("two"), _offer("three")],
    ]
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: batches.pop(0))
    runner = CliRunner()

    for _ in range(3):
        result = runner.invoke(app, ["collect", "--force"])
        assert result.exit_code == 0, result.output

    with database.connect() as connection:
        closed_two = connection.execute(
            select(offers.c.closed_at, offers.c.missed_runs).where(
                offers.c.id == "justjoin:two"
            )
        ).one()
    assert closed_two.closed_at == datetime.date.today()
    assert closed_two.missed_runs == 2

    result = runner.invoke(app, ["collect", "--force"])
    assert result.exit_code == 0, result.output

    with database.connect() as connection:
        two = (
            connection.execute(select(offers).where(offers.c.id == "justjoin:two"))
            .mappings()
            .one()
        )
        one_salary = (
            connection.execute(
                select(salaries).where(salaries.c.offer_id == "justjoin:one")
            )
            .mappings()
            .one()
        )
        stored_skills = connection.execute(
            select(skills.c.skill, skills.c.kind)
            .where(skills.c.offer_id == "justjoin:one")
            .order_by(skills.c.kind)
        ).all()
        reopen_events = connection.execute(
            select(events.c.kind).where(events.c.text == "Reopened justjoin:two")
        ).all()

    assert two["missed_runs"] == 0
    assert two["closed_at"] is None
    assert two["first_missed_at"] is None
    assert one_salary["gross_net"] == "net_plus_vat"
    assert (
        one_salary["min_pln_month"],
        one_salary["max_pln_month"],
        one_salary["min_pln_hour"],
        one_salary["max_pln_hour"],
    ) == (20000, 25000, 20000 / 168, 25000 / 168)
    assert stored_skills == [("REST API", "nice"), ("Python", "required")]
    assert reopen_events == [("offer_reopened",)]


def test_quick_collect_closes_after_three_misses_and_skips_existing_normalization(
    database, monkeypatch
) -> None:
    import job_radar.cli as cli

    steady = [_offer(f"steady-{index}") for index in range(4)]
    batches = [[*steady, _offer("missing")], steady, steady, steady]
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: batches.pop(0))
    normalize_calls = []
    original_normalize = cli._normalize_offer

    def count_normalization(offer, *args):
        normalize_calls.append(offer.external_id)
        return original_normalize(offer, *args)

    monkeypatch.setattr(cli, "_normalize_offer", count_normalization)
    runner = CliRunner()
    for _ in range(4):
        result = runner.invoke(app, ["collect", "--quick"])
        assert result.exit_code == 0, result.output

    with database.connect() as connection:
        missing = connection.execute(
            select(offers.c.closed_at, offers.c.missed_runs).where(
                offers.c.id == "justjoin:missing"
            )
        ).one()
        active = connection.execute(
            select(
                intraday_metrics.c.value,
                intraday_metrics.c.n,
            )
            .where(
                intraday_metrics.c.instrument_id == "PY",
                intraday_metrics.c.metric == "active",
                intraday_metrics.c.segment == "all",
            )
            .order_by(intraday_metrics.c.ts.desc())
            .limit(1)
        ).one()
        ads = connection.execute(
            select(intraday_metrics.c.value, intraday_metrics.c.n)
            .where(
                intraday_metrics.c.instrument_id == "PY",
                intraday_metrics.c.metric == "ads",
                intraday_metrics.c.segment == "all",
            )
            .order_by(intraday_metrics.c.ts.desc())
            .limit(1)
        ).one()
        closed = connection.execute(
            select(intraday_metrics.c.value)
            .where(
                intraday_metrics.c.instrument_id == "PY",
                intraday_metrics.c.metric == "closed",
                intraday_metrics.c.segment == "all",
            )
            .order_by(intraday_metrics.c.ts.desc())
            .limit(1)
        ).scalar_one()

    assert missing.closed_at == datetime.date.today()
    assert missing.missed_runs == 3
    assert active.value == 1
    assert active.n == 1
    assert ads.value == 4
    assert ads.n == 4
    assert closed == 1
    assert normalize_calls == [f"steady-{index}" for index in range(4)] + ["missing"]


def test_candle_api_aggregates_intraday_points_and_volume(database) -> None:
    from job_radar.web.app import app as web_app

    start = datetime.datetime.now(datetime.timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    with database.begin() as connection:
        connection.execute(
            fx_rates.insert().values(
                date=datetime.date.today(), currency="EUR", rate_pln=4.3
            )
        )
        for offset, value, new_count, closed_count in (
            (5, 100, 2, 0),
            (55, 120, 3, 1),
            (65, 110, 0, 0),
            (115, 105, 0, 2),
        ):
            timestamp = start + datetime.timedelta(minutes=offset)
            connection.execute(
                intraday_metrics.insert().values(
                    ts=timestamp,
                    instrument_id="PY",
                    metric="active",
                    segment="all",
                    value=value,
                    n=int(value),
                )
            )
            for metric, count in (("new", new_count), ("closed", closed_count)):
                connection.execute(
                    intraday_metrics.insert().values(
                        ts=timestamp,
                        instrument_id="PY",
                        metric=metric,
                        segment="all",
                        value=count,
                        n=count,
                    )
                )

    response = TestClient(web_app).get(
        "/api/candles",
        params={"ticker": "PY", "timeframe": "1h", "period": 2},
    )
    assert response.status_code == 200
    candles = response.json()["candles"]
    assert response.json()["exchange_rates"] == {"PLN": 1.0, "EUR": 4.3}
    assert len(candles) == 2
    assert (
        candles[0]["open"],
        candles[0]["high"],
        candles[0]["low"],
        candles[0]["close"],
    ) == (
        100,
        120,
        100,
        120,
    )
    assert candles[0]["new"] == 3
    assert candles[0]["closed"] == 1
    assert candles[1]["closed"] == 2


def test_suspicious_run_does_not_update_or_close_offers(database, monkeypatch) -> None:
    initial = [_offer(str(index), (10000, 12000)) for index in range(5)]
    reduced = [_offer("0", (1000, 1200)), _offer("new", (10000, 12000))]
    batches = [initial, reduced]
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: batches.pop(0))
    runner = CliRunner()

    assert runner.invoke(app, ["collect", "--force"]).exit_code == 0
    result = runner.invoke(app, ["collect", "--force"])
    assert result.exit_code == 0, result.output

    with database.connect() as connection:
        statuses = (
            connection.execute(select(runs.c.status).order_by(runs.c.id))
            .scalars()
            .all()
        )
        original = connection.execute(
            select(salaries.c.min_pln_month).where(salaries.c.offer_id == "justjoin:0")
        ).scalar_one()
        closed = connection.execute(
            select(offers.c.closed_at).where(offers.c.id == "justjoin:1")
        ).scalar_one()

    assert statuses == ["ok", "suspicious"]
    assert original == 10000
    assert closed is None
    assert "Suspicious collection" in result.output


def test_non_pln_salary_uses_nbp_rate(database, monkeypatch) -> None:
    offer = _offer("eur", (100, 200))
    offer.salaries[0].update(currency="EUR", unit="hour", gross=True)
    calls = []

    class Response:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    rate_day = datetime.date.today() - datetime.timedelta(days=1)

    def fake_get(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            return Response(404)
        return Response(
            200,
            {"rates": [{"mid": 2.0, "effectiveDate": rate_day.isoformat()}]},
        )

    monkeypatch.setattr("job_radar.normalize.fx.httpx.get", fake_get)
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: [offer])
    result = CliRunner().invoke(app, ["collect", "--force"])
    assert result.exit_code == 0, result.output

    with database.connect() as connection:
        salary = (
            connection.execute(
                select(salaries).where(salaries.c.offer_id == "justjoin:eur")
            )
            .mappings()
            .one()
        )
        cached_rates = connection.execute(select(fx_rates)).all()
        assert rate_to_pln(connection, "EUR", datetime.date.today()) == 2.0
    assert salary["currency"] == "EUR"
    assert salary["min_pln_month"] == 33600
    assert salary["max_pln_month"] == 67200
    assert salary["min_pln_hour"] == 200
    assert salary["max_pln_hour"] == 400
    assert cached_rates == [(rate_day, "EUR", 2.0)]
    assert len(calls) == 2


def test_collect_computes_instrument_daily_metrics(database, monkeypatch) -> None:
    first = _offer("first", (20000, 24000))
    second = _offer("second", (24000, 28000))
    first.title = "Python Machine Learning Engineer"
    second.title = "Python LLM Engineer"
    first.company = "First Co"
    second.company = "Second Co"
    first.skills = [
        {"name": "Python", "kind": "required", "group": "tech_skills"},
        {"name": "Communication", "kind": "required", "group": "soft_skills"},
        {"name": "PyTorch", "kind": "required", "group": "tech_tools"},
        {"name": "Docker", "kind": "required", "group": None},
    ]
    second.skills = [
        {"name": "Python", "kind": "required", "group": "tech_skills"},
        {"name": "Communication", "kind": "nice", "group": "soft_skills"},
        {"name": "RAG", "kind": "required", "group": "tech_skills"},
    ]
    first.languages = [{"code": "English", "level": "C1"}]
    second.languages = [{"code": "English", "level": "B2"}]
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: [first, second])
    result = CliRunner().invoke(app, ["collect", "--force"])
    assert result.exit_code == 0, result.output

    with database.connect() as connection:
        rows = connection.execute(
            select(
                daily_metrics.c.metric,
                daily_metrics.c.value,
                daily_metrics.c.n,
            ).where(
                daily_metrics.c.instrument_id == "PY",
                daily_metrics.c.date == datetime.date.today(),
                daily_metrics.c.segment == "all",
                daily_metrics.c.metric.in_(
                    (
                        "active",
                        "ads",
                        "salary_b2b_month",
                        "salary_b2b_hour",
                        "salary_disclosed_share",
                        "junior_share",
                        "remote_share",
                        "agency_share",
                        "lang_share:english",
                        "skill_share:Python:required",
                        "skill_share:Docker:required",
                    )
                ),
            )
        ).all()
    metrics = {row.metric: (row.value, row.n) for row in rows}
    assert metrics["active"] == (2.0, 2)
    assert metrics["ads"] == (2.0, 2)
    assert metrics["salary_b2b_month"] == (24000.0, 2)
    assert metrics["salary_b2b_hour"] == (24000 / 168, 2)
    assert metrics["salary_disclosed_share"] == (100.0, 2)
    assert metrics["junior_share"] == (0.0, 2)
    assert metrics["remote_share"] == (100.0, 2)
    assert metrics["agency_share"] == (0.0, 2)
    assert metrics["lang_share:english"] == (100.0, 2)
    assert metrics["skill_share:Python:required"] == (100.0, 2)
    assert metrics["skill_share:Docker:required"] == (50.0, 2)

    from job_radar.web.app import app as web_app

    payload = TestClient(web_app).get("/api/instrument/PY").json()
    assert payload["total"] == 2
    assert all(skill["type"] != "language" for skill in payload["technical_skills"])
    assert [skill["skill"] for skill in payload["technical_skills"]] == [
        "Docker",
        "PyTorch",
        "RAG",
    ]
    assert payload["technical_skills"][0] == {
        "skill": "Docker",
        "type": "devops",
        "type_label": "DevOps и инфраструктура",
        "count": 1,
        "required": 1,
        "nice": 0,
        "share": 50.0,
    }
    assert payload["tech_skill_stats"]["median"] == 1.5
    assert "buckets" not in payload["tech_skill_stats"]
    communication = payload["soft_skills"][0]
    assert communication["skill"] == "Communication"
    assert (communication["required"], communication["nice"]) == (1, 1)
    assert communication["count"] == 2
    assert communication["share"] == 100.0
    assert any(skill["skill"] == "Docker" for skill in payload["technical_skills"])
    companies_by_name = {item["name"]: item for item in payload["top_companies"]}
    assert companies_by_name["First Co"] == {
        "name": "First Co",
        "count": 1,
        "salary_share": 100.0,
    }
    assert payload["languages"][0]["language"] == "english"
    assert payload["languages"][0]["levels"] == [
        {"level": "B2", "count": 1, "share": 50.0},
        {"level": "C1", "count": 1, "share": 50.0},
    ]

    directions = TestClient(web_app).get("/api/ai/directions?period=10").json()
    direction_points = {item["id"]: item["points"] for item in directions["directions"]}
    assert direction_points["machine_learning"][0]["value"] == 1
    assert direction_points["genai"][0]["value"] == 1
    with database.connect() as connection:
        started_at = connection.execute(
            select(runs.c.started_at)
            .where(runs.c.source == "justjoin", runs.c.status == "ok")
            .order_by(runs.c.id.desc())
            .limit(1)
        ).scalar_one()
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=datetime.timezone.utc)
    assert direction_points["genai"][0]["ts"] == pytest.approx(
        started_at.astimezone().timestamp()
    )
    quick_result = CliRunner().invoke(app, ["collect", "--quick"])
    assert quick_result.exit_code == 0, quick_result.output
    hourly_directions = TestClient(web_app).get("/api/ai/directions?period=10").json()
    hourly_points = {
        item["id"]: item["points"] for item in hourly_directions["directions"]
    }
    assert hourly_points["machine_learning"][0]["value"] == 1
    assert hourly_points["genai"][0]["value"] == 1


def test_manual_update_endpoint_runs_quick_collection(database, monkeypatch) -> None:
    import job_radar.cli as cli
    from job_radar.web.app import app as web_app

    calls = []
    monkeypatch.setattr(cli, "collect", lambda **kwargs: calls.append(kwargs))
    client = TestClient(web_app)
    response = client.post("/api/manual-update")

    assert response.status_code == 202
    assert calls == [{"force": True, "quick": True}]
    assert client.get("/api/manual-update").json() == {
        "status": "completed",
        "error": None,
    }


def test_salary_candles_skip_empty_medians_and_report_change(database) -> None:
    from job_radar.web.app import app as web_app

    start = datetime.datetime.now(datetime.timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    with database.begin() as connection:
        for offset, segment, value, n in (
            (5, "all", 20000, 5),
            (55, "all", 0, 0),
            (65, "all", 21000, 6),
            (5, "mid", 18000, 3),
            (65, "mid", 17100, 3),
        ):
            connection.execute(
                intraday_metrics.insert().values(
                    ts=start + datetime.timedelta(minutes=offset),
                    instrument_id="PY",
                    metric="salary_b2b_month",
                    segment=segment,
                    value=value,
                    n=n,
                )
            )

    payload = (
        TestClient(web_app)
        .get(
            "/api/candles",
            params={
                "ticker": "PY",
                "metric": "salary_b2b_month",
                "timeframe": "1h",
                "period": 2,
            },
        )
        .json()
    )
    assert [
        (candle["open"], candle["high"], candle["low"], candle["close"])
        for candle in payload["candles"]
    ] == [(20000, 20000, 20000, 20000), (20000, 21000, 20000, 21000)]
    changes = payload["salary_changes"]
    assert changes["all"] == {
        "current": 21000.0,
        "n": 6,
        "previous": 20000.0,
        "delta": 1000.0,
        "change_pct": 5.0,
    }
    assert changes["mid"]["delta"] == -900.0
    assert changes["mid"]["change_pct"] == -5.0
    assert changes["senior"]["current"] is None
    assert changes["senior"]["delta"] is None


def test_quick_collect_does_not_store_empty_salary_median(
    database, monkeypatch
) -> None:
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: [_offer("no-salary")])
    result = CliRunner().invoke(app, ["collect", "--quick"])
    assert result.exit_code == 0, result.output
    with database.connect() as connection:
        salary_rows = connection.execute(
            select(intraday_metrics.c.value).where(
                intraday_metrics.c.metric == "salary_b2b_month"
            )
        ).all()
        active_rows = connection.execute(
            select(intraday_metrics.c.value).where(
                intraday_metrics.c.metric == "active",
                intraday_metrics.c.instrument_id == "PY",
                intraday_metrics.c.segment == "all",
            )
        ).all()
    assert salary_rows == []
    assert active_rows == [(1.0,)]


def test_quick_collect_updates_daily_metrics(database, monkeypatch) -> None:
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: [_offer("daily-1")])
    result = CliRunner().invoke(app, ["collect", "--quick"])
    assert result.exit_code == 0, result.output
    assert "daily metrics" in result.output
    with database.connect() as connection:
        active = connection.execute(
            select(daily_metrics.c.value).where(
                daily_metrics.c.metric == "active",
                daily_metrics.c.instrument_id == "PY",
                daily_metrics.c.segment == "all",
            )
        ).all()
    assert active == [(1.0,)]


def _count_statements(engine):
    from sqlalchemy import event

    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    return statements, lambda: event.remove(engine, "before_cursor_execute", record)


@pytest.mark.parametrize("size", [5, 60])
def test_collection_writes_in_batches_regardless_of_offer_count(
    database, monkeypatch, size
) -> None:
    offers_batch = [
        _offer(f"bulk-{index}", (20000, 25000) if index % 2 else None)
        for index in range(size)
    ]
    rounds = [offers_batch, offers_batch[: size - 1]]
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: rounds.pop(0))
    runner = CliRunner()
    first = runner.invoke(app, ["collect", "--quick"])
    assert first.exit_code == 0, first.output
    statements, stop = _count_statements(database)
    try:
        second = runner.invoke(app, ["collect", "--quick"])
    finally:
        stop()
    assert second.exit_code == 0, second.output
    writes = [
        statement
        for statement in statements
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        and " instruments " not in f" {statement} "
    ]
    assert len(writes) < 16, writes
    with database.connect() as connection:
        stored = connection.execute(select(func.count()).select_from(offers)).scalar()
        missed = connection.execute(
            select(offers.c.missed_runs).where(
                offers.c.id == f"justjoin:bulk-{size - 1}"
            )
        ).scalar()
        contracts = connection.execute(
            select(func.count()).select_from(offer_contracts)
        ).scalar()
    assert stored == size
    assert missed == 1
    assert contracts == size // 2


def test_candle_buckets_follow_warsaw_calendar() -> None:
    from job_radar.web.app import _bucket_start, _candle_timeline

    thursday_evening = datetime.datetime(
        2026, 12, 10, 23, 30, tzinfo=datetime.timezone.utc
    )
    assert _bucket_start(thursday_evening, "1d") == datetime.datetime(2026, 12, 11)
    assert _bucket_start(thursday_evening, "1w") == datetime.datetime(2026, 12, 7)
    assert _bucket_start(thursday_evening, "4h") == datetime.datetime(2026, 12, 11, 0)
    timeline = _candle_timeline(
        thursday_evening - datetime.timedelta(days=30), thursday_evening, "1w"
    )
    assert len(timeline) == 25
    assert all(
        datetime.datetime.fromtimestamp(
            point, datetime.timezone(datetime.timedelta(hours=1))
        ).weekday()
        == 0
        for point in timeline[-5:]
    )


def test_quick_collect_skips_when_recent_run_exists(database, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(
        JustJoinSource, "fetch", lambda self: calls.append(1) or [_offer("1", None)]
    )
    with database.begin() as connection:
        connection.execute(
            runs.insert().values(
                source=JustJoinSource.name,
                started_at=datetime.datetime.now(datetime.timezone.utc)
                - datetime.timedelta(minutes=20),
                finished_at=datetime.datetime.now(datetime.timezone.utc),
                trigger="quick",
                offers_count=1,
                status="ok",
            )
        )
    runner = CliRunner()

    skipped = runner.invoke(app, ["collect", "--quick", "--skip-if-recent", "50"])
    assert skipped.exit_code == 0, skipped.output
    assert "skipping" in skipped.output
    assert calls == []

    collected = runner.invoke(app, ["collect", "--quick", "--skip-if-recent", "10"])
    assert collected.exit_code == 0, collected.output
    assert calls == [1]
