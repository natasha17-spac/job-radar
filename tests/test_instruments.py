import json
from pathlib import Path

import sqlalchemy as sa
import yaml

from job_radar.config import ROOT, get_settings
from job_radar.database import get_engine
from job_radar.initialize import initialize
from job_radar.metrics import _matches
from job_radar.schema import instruments
from job_radar.sources.justjoin import JustJoinSource


def _rules(ticker: str) -> dict:
    data = yaml.safe_load(
        (ROOT / "config" / "instruments.yaml").read_text(encoding="utf-8")
    )
    return next(item["rules"] for item in data if item["ticker"] == ticker)


def _offer(title: str, category: str = "unknown") -> dict:
    return {"title": title, "category": category}


def test_title_words_match_only_whole_words() -> None:
    ai = _rules("AI")
    assert _matches(ai, _offer("Senior AI Engineer"), [], set())
    assert _matches(ai, _offer("Fullstack Software Engineer (AI-native)"), [], set())
    assert not _matches(ai, _offer("Trainee Data Engineer"), [], set())
    assert not _matches(ai, _offer("Mid/Senior Mainframe Engineer"), [], set())
    assert not _matches(ai, _offer("Analiza AML"), [], set())
    assert not _matches(ai, _offer("Senior HTML Developer"), [], set())
    mobile = _rules("MOBILE")
    assert _matches(mobile, _offer("Senior Software Engineer (iOS)"), [], set())
    assert not _matches(mobile, _offer("Product Manager – Kioski"), [], set())


def test_specialty_uses_source_category() -> None:
    qa = _rules("QA")
    assert _matches(qa, _offer("Senior Engineer", "testing"), [], set())
    assert not _matches(qa, _offer("Senior Engineer", "java"), [], set())
    front = _rules("FRONT")
    assert _matches(front, _offer("Senior React Developer"), [], set())
    assert _matches(front, _offer("Senior Angular Developer"), [], set())
    assert not _matches(front, _offer("Fullstack Developer (Java+Angular)"), [], set())


def test_technology_counts_only_required_skills() -> None:
    python = _rules("PY")
    required = [{"skill": "Python", "kind": "required"}]
    nice = [{"skill": "Python", "kind": "nice"}]
    assert _matches(python, _offer("Data Engineer"), required, set())
    assert not _matches(python, _offer("Java Developer"), nice, set())


def test_justjoin_parser_reads_offer_category() -> None:
    fixture = Path(__file__).parent / "fixtures/justjoin/sample.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    raw_offer = payload["data"][0]
    offer = JustJoinSource(sleeper=lambda _: None)._parse_offer(raw_offer)
    assert offer.category == raw_offer["category"]["key"]
    without_category = {
        key: value for key, value in raw_offer.items() if key != "category"
    }
    parsed = JustJoinSource(sleeper=lambda _: None)._parse_offer(without_category)
    assert parsed.category == "unknown"


def test_initialize_syncs_config_and_hides_removed_instruments(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'jobs.sqlite'}")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        initialize()
        engine = get_engine()
        with engine.begin() as connection:
            connection.execute(
                sa.insert(instruments).values(
                    id="REACT+",
                    ticker="REACT+",
                    name="React+",
                    section="Мои корзины",
                    rules_json="{}",
                    position=99,
                    visible=True,
                    color="#2962FF",
                )
            )
            connection.execute(
                sa.update(instruments)
                .where(instruments.c.id == "FRONT")
                .values(section="Направления", name="Frontend")
            )
        initialize()
        with engine.connect() as connection:
            rows = {
                row.id: row
                for row in connection.execute(
                    sa.select(
                        instruments.c.id,
                        instruments.c.section,
                        instruments.c.name,
                        instruments.c.visible,
                    )
                )
            }
        assert rows["REACT+"].visible is False
        assert rows["FRONT"].section == "Специальности"
        assert rows["FRONT"].name == "Frontend-разработчик"
        assert rows["FRONT"].visible is True
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
