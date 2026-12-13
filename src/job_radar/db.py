from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "jobs.sqlite"
MIGRATIONS_DIR = ROOT / "migrations"


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations "
        "(filename TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        applied = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE filename = ?", (path.name,)
        ).fetchone()
        if applied:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO schema_migrations (filename, applied_at) "
            "VALUES (?, datetime('now'))",
            (path.name,),
        )
    conn.commit()
