import sqlite3

import sqlalchemy as sa

from job_radar.config import get_settings
from job_radar.database import get_engine
from job_radar.initialize import initialize


def test_legacy_database_migrates_without_losing_offers(tmp_path, monkeypatch) -> None:
    database_path = tmp_path / "jobs.sqlite"
    legacy = sqlite3.connect(database_path)
    legacy.executescript(
        """
        CREATE TABLE offers (
          id TEXT PRIMARY KEY, source TEXT NOT NULL, url TEXT NOT NULL,
          title TEXT NOT NULL, company TEXT NOT NULL,
          company_type TEXT NOT NULL DEFAULT 'unknown',
          seniority TEXT NOT NULL DEFAULT 'unknown',
          work_mode TEXT NOT NULL DEFAULT 'unknown',
          language_of_ad TEXT NOT NULL DEFAULT 'unknown',
          description TEXT NOT NULL DEFAULT '',
          first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, closed_at TEXT,
          dedupe_key TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active'
        );
        CREATE TABLE offer_locations (
          offer_id TEXT NOT NULL, city TEXT NOT NULL,
          country TEXT NOT NULL DEFAULT 'unknown',
          is_poland INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE salaries (
          offer_id TEXT NOT NULL, contract TEXT NOT NULL, min_raw REAL,
          max_raw REAL, currency TEXT NOT NULL, period TEXT NOT NULL,
          gross_net TEXT NOT NULL, min_pln_month REAL, max_pln_month REAL,
          min_pln_hour REAL, max_pln_hour REAL
        );
        CREATE TABLE skills (
          offer_id TEXT NOT NULL, skill TEXT NOT NULL, raw_skill TEXT NOT NULL,
          kind TEXT NOT NULL
        );
        CREATE TABLE runs (
          id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL,
          finished_at TEXT, source TEXT NOT NULL,
          offers_count INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
          error TEXT, tracking_complete INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE saved_views (
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
          filters_json TEXT NOT NULL, is_default INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE offer_groups (offer_id TEXT NOT NULL, "group" TEXT NOT NULL);
        CREATE TABLE snapshots (
          date TEXT NOT NULL, offer_id TEXT NOT NULL,
          PRIMARY KEY (date, offer_id)
        );
        CREATE TABLE run_offers (
          run_id INTEGER NOT NULL, offer_id TEXT NOT NULL,
          PRIMARY KEY (run_id, offer_id)
        );
        """
    )
    legacy.execute(
        "INSERT INTO offers "
        "(id, source, url, title, company, first_seen, last_seen, dedupe_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "justjoin:retained",
            "justjoin",
            "https://justjoin.it/job-offer/retained",
            "Python Developer",
            "Example",
            "2025-01-01",
            "2025-01-02",
            "example|python developer|unknown",
        ),
    )
    legacy.execute(
        "INSERT INTO offer_locations (offer_id, city, country, is_poland) "
        "VALUES (?, ?, ?, ?)",
        ("justjoin:retained", "Warszawa", "Poland", 1),
    )
    legacy.execute(
        "INSERT INTO salaries "
        "(offer_id, contract, min_raw, max_raw, currency, period, gross_net, "
        "min_pln_month, max_pln_month, min_pln_hour, max_pln_hour) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "justjoin:retained",
            "b2b",
            10000,
            12000,
            "PLN",
            "month",
            "net_plus_vat",
            10000,
            12000,
            10000 / 168,
            12000 / 168,
        ),
    )
    legacy.execute(
        "INSERT INTO skills (offer_id, skill, raw_skill, kind) VALUES (?, ?, ?, ?)",
        ("justjoin:retained", "Python", "Python", "required"),
    )
    legacy.commit()
    legacy.close()

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        initialize()
        engine = get_engine()
        inspector = sa.inspect(engine)
        with engine.connect() as connection:
            offer = connection.execute(
                sa.text(
                    "SELECT title, company, missed_runs, first_missed_at "
                    "FROM offers WHERE id=:id"
                ),
                {"id": "justjoin:retained"},
            ).one()
            assert tuple(offer) == ("Python Developer", "Example", 0, None)
            table_names = set(inspector.get_table_names())
            assert not {"offer_groups", "snapshots", "run_offers"} & table_names
            assert (
                connection.scalar(sa.text("SELECT COUNT(*) FROM offer_languages")) == 0
            )
            salary = connection.execute(
                sa.text(
                    "SELECT contract, min_pln_month, max_pln_month "
                    "FROM salaries WHERE offer_id=:id"
                ),
                {"id": "justjoin:retained"},
            ).one()
            assert tuple(salary) == ("b2b", 10000, 12000)
            assert (
                connection.scalar(
                    sa.text("SELECT city FROM offer_locations WHERE offer_id=:id"),
                    {"id": "justjoin:retained"},
                )
                == "Warszawa"
            )
            assert (
                connection.scalar(
                    sa.text("SELECT skill FROM skills WHERE offer_id=:id"),
                    {"id": "justjoin:retained"},
                )
                == "Python"
            )
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
