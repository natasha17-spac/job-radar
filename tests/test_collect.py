import datetime

import pytest
from sqlalchemy import select
from typer.testing import CliRunner

from job_radar.cli import app
from job_radar.config import get_settings
from job_radar.database import get_engine
from job_radar.initialize import initialize
from job_radar.models import RawOffer
from job_radar.normalize.fx import rate_to_pln
from job_radar.schema import events, fx_rates, offers, runs, salaries, skills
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
