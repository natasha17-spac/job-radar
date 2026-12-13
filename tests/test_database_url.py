from job_radar.config import get_settings
from job_radar.database import database_url


def test_neon_url_uses_psycopg_and_unpooled_for_migrations(monkeypatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:secret@ep-x-pooler.example.neon.tech/db?sslmode=require",
    )
    monkeypatch.setenv(
        "DATABASE_URL_UNPOOLED",
        "postgresql://user:secret@ep-x.example.neon.tech/db?sslmode=require",
    )
    get_settings.cache_clear()
    pooled = database_url()
    direct = database_url(unpooled=True)
    assert pooled.startswith("postgresql+psycopg://")
    assert "-pooler" in pooled
    assert direct.startswith("postgresql+psycopg://")
    assert "-pooler" not in direct
    assert "sslmode=require" in direct


def test_sqlite_ignores_unpooled_url(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'a.sqlite'}")
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "postgresql://u:p@h/db")
    get_settings.cache_clear()
    assert database_url(unpooled=True).startswith("sqlite:///")
