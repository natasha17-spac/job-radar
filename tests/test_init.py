import sqlalchemy as sa

from job_radar.config import get_settings
from job_radar.database import get_engine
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
            assert connection.scalar(sa.text("SELECT COUNT(*) FROM companies")) == 49
            offer_columns = {
                column["name"] for column in inspector.get_columns("offers")
            }
            assert {"first_missed_at", "missed_runs", "ad_language"} <= offer_columns
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_settings.cache_clear()
