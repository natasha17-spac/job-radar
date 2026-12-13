from job_radar.web import app as web


def test_cached_responses_are_reused_until_data_version_changes(monkeypatch) -> None:
    versions = iter([(1, "a"), (1, "a"), (2, "b")])
    monkeypatch.setattr(web, "_cache_enabled", lambda: True)
    monkeypatch.setattr(web, "_read_data_version", lambda: next(versions))
    monkeypatch.setattr(web, "CACHE_VERSION_TTL_SECONDS", 0)
    web.response_cache.clear()
    web.cache_state.update(version=None, checked_at=0.0, warmed=None)
    calls = []

    @web._cached
    def compute(ticker: str):
        calls.append(ticker)
        return {"ticker": ticker, "call": len(calls)}

    first = compute(ticker="PY")
    second = compute(ticker="PY")
    after_collect = compute(ticker="PY")

    assert first == second == {"ticker": "PY", "call": 1}
    assert after_collect == {"ticker": "PY", "call": 2}
    assert calls == ["PY", "PY"]
    web.response_cache.clear()
    web.cache_state.update(version=None, checked_at=0.0, warmed=None)


def test_cache_is_off_for_sqlite() -> None:
    assert web._cache_enabled() is False
