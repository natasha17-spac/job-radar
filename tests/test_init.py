import sqlalchemy as sa

from job_radar.config import get_settings
from job_radar.database import get_engine
from job_radar.db import connect as connect_legacy
from job_radar.initialize import initialize
from job_radar.schema import metadata


def test_init_creates_schema_and_seeds_configuration(tmp_path, monkeypatch):
    database_path = tmp_path / "nested" / "jobs.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        table_names = initialize()
        engine = get_engine()
        inspector = sa.inspect(engine)

        assert set(table_names) == set(metadata.tables)
        assert set(table_names) <= set(inspector.get_table_names())
        with engine.connect() as connection:
            assert connection.scalar(sa.text("SELECT COUNT(*) FROM instruments")) == 21
            assert connection.scalar(sa.text("SELECT COUNT(*) FROM companies")) == 23

        monkeypatch.setattr("job_radar.db.DB_PATH", database_path)
        legacy_connection = connect_legacy()
        try:
            offer_columns = {
                row["name"]
                for row in legacy_connection.execute("PRAGMA table_info(offers)")
            }
            assert {"description", "language_of_ad", "status"} <= offer_columns
            assert (
                legacy_connection.execute("SELECT COUNT(*) FROM run_offers").fetchone()[
                    0
                ]
                == 0
            )
        finally:
            legacy_connection.close()
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
