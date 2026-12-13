import pytest

from job_radar.config import get_settings
from job_radar.database import get_engine


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'isolated.sqlite'}")
    monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
    get_settings.cache_clear()
    get_engine.cache_clear()
    yield
    get_engine.cache_clear()
    get_settings.cache_clear()
