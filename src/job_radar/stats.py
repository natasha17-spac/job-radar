from datetime import date, timedelta

from sqlalchemy import and_, func, or_, select

from job_radar.schema import offers, skills


def _active_counts(connection, day: date) -> tuple[int, int]:
    active = and_(
        offers.c.first_seen <= day,
        or_(offers.c.closed_at.is_(None), offers.c.closed_at > day),
    )
    row = connection.execute(
        select(
            func.count(func.distinct(offers.c.dedupe_key)).label("unique_count"),
            func.count(offers.c.id).label("ad_count"),
        ).where(active)
    ).one()
    return int(row.unique_count or 0), int(row.ad_count or 0)


def active_unique_count(connection, day: str) -> int:
    return _active_counts(connection, date.fromisoformat(day))[0]


def active_daily(connection, from_day: str, to_day: str) -> list[dict[str, str | int]]:
    start = date.fromisoformat(from_day)
    end = date.fromisoformat(to_day)
    rows = []
    current = start
    while current <= end:
        unique_count, ad_count = _active_counts(connection, current)
        rows.append(
            {
                "date": current.isoformat(),
                "unique_count": unique_count,
                "ad_count": ad_count,
            }
        )
        current += timedelta(days=1)
    return rows


def top_skills(connection, limit: int = 20) -> list[dict]:
    rows = connection.execute(
        select(
            skills.c.skill,
            skills.c.kind,
            func.count().label("count"),
        )
        .join(offers, offers.c.id == skills.c.offer_id)
        .where(offers.c.closed_at.is_(None))
        .group_by(skills.c.skill, skills.c.kind)
        .order_by(func.count().desc())
        .limit(limit)
    ).mappings()
    return [dict(row) for row in rows]
