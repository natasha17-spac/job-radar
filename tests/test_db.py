from job_radar.db import connect


def test_database_migrates(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("job_radar.db.DB_PATH", tmp_path / "jobs.sqlite")
    monkeypatch.setattr("job_radar.db.DATA_DIR", tmp_path)
    conn = connect()
    names = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert "offers" in names
    assert "saved_views" in names
    conn.close()
