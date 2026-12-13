from typer.testing import CliRunner

from job_radar.cli import app
from job_radar.db import connect
from job_radar.models import RawOffer
from job_radar.sources.justjoin import JustJoinSource


def _offer(external_id: str, salary: tuple[int, int] | None = None) -> RawOffer:
    salaries = []
    if salary:
        salaries = [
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
        salaries=salaries,
        skills=[
            {"name": "Python", "kind": "required"},
            {"name": "REST APIs", "kind": "nice"},
        ],
    )


def test_collect_normalizes_offers_and_closes_after_two_misses(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr("job_radar.db.DB_PATH", tmp_path / "jobs.sqlite")
    monkeypatch.setattr("job_radar.db.DATA_DIR", tmp_path)
    batches = [
        [_offer("one", (20000, 25000)), _offer("two")],
        [_offer("one", (8000, 10000))],
        [_offer("one", (8000, 10000))],
    ]
    monkeypatch.setattr(JustJoinSource, "fetch", lambda self: batches.pop(0))
    runner = CliRunner()

    for collection in range(3):
        result = runner.invoke(app, ["collect", "--force"])
        assert result.exit_code == 0, result.output
        if collection == 1:
            conn = connect()
            status = conn.execute(
                "SELECT status FROM offers WHERE id='justjoin:one'"
            ).fetchone()["status"]
            conn.close()
            assert status == "suspicious"

    conn = connect()
    one = conn.execute(
        "SELECT seniority, status, dedupe_key FROM offers WHERE id='justjoin:one'"
    ).fetchone()
    two = conn.execute(
        "SELECT closed_at FROM offers WHERE id='justjoin:two'"
    ).fetchone()
    one_salary = conn.execute(
        "SELECT min_pln_month, max_pln_month, min_pln_hour, max_pln_hour, gross_net "
        "FROM salaries WHERE offer_id='justjoin:one'"
    ).fetchone()
    locations = conn.execute(
        "SELECT city, country, is_poland FROM offer_locations "
        "WHERE offer_id='justjoin:one'"
    ).fetchall()
    skills = conn.execute(
        "SELECT skill, kind FROM skills WHERE offer_id='justjoin:one' ORDER BY kind"
    ).fetchall()
    assert one["seniority"] == "senior"
    assert one["status"] == "active"
    assert one["dedupe_key"] == "example|python developer|8000-10000"
    assert two["closed_at"] is not None
    assert tuple(one_salary) == (8000, 10000, 8000 / 168, 10000 / 168, "net")
    assert [(row["city"], row["country"], row["is_poland"]) for row in locations] == [
        ("Warszawa", "Poland", 1)
    ]
    assert [(row["skill"], row["kind"]) for row in skills] == [
        ("REST API", "nice"),
        ("Python", "required"),
    ]
    conn.close()
