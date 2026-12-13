import sqlite3
from datetime import date, timedelta


def active_unique_count(conn: sqlite3.Connection, day: str) -> int:
    row = conn.execute(
        "SELECT COUNT(DISTINCT o.dedupe_key) FROM snapshots s "
        "JOIN offers o ON o.id=s.offer_id WHERE s.date=?",
        (day,),
    ).fetchone()
    return int(row[0] or 0)


def active_daily(conn: sqlite3.Connection, from_day: str, to_day: str) -> list[dict]:
    rows = conn.execute(
        "SELECT s.date, COUNT(DISTINCT o.dedupe_key) AS unique_count, "
        "COUNT(DISTINCT s.offer_id) AS ad_count "
        "FROM snapshots s JOIN offers o ON o.id=s.offer_id "
        "WHERE s.date BETWEEN ? AND ? GROUP BY s.date ORDER BY s.date",
        (from_day, to_day),
    ).fetchall()
    return [dict(row) for row in rows]


def top_skills(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT skill, kind, COUNT(*) AS count FROM skills "
        "GROUP BY skill, kind ORDER BY count DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]
