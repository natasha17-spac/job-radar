import json
from collections import defaultdict
from datetime import datetime
from statistics import median

from sqlalchemy import delete, insert, select

from job_radar.ai_directions import AI_DIRECTIONS, matches_ai_segment
from job_radar.metrics import LEVELS, _matches
from job_radar.schema import (
    instruments,
    intraday_metrics,
    offer_instruments,
    offers,
    salaries,
    skills,
)


def refresh_instrument_links(connection, offer_ids: set[str]) -> None:
    if not offer_ids:
        return
    instrument_rows = (
        connection.execute(select(instruments).where(instruments.c.visible.is_(True)))
        .mappings()
        .all()
    )
    instrument_rules = [
        (row["id"], row["ticker"], json.loads(row["rules_json"]))
        for row in instrument_rows
    ]
    # Only the columns instrument matching reads; select(offers)/select(skills)
    # would ship every column of every row over the network.
    offer_rows = (
        connection.execute(
            select(offers.c.id, offers.c.title, offers.c.category).where(
                offers.c.id.in_(offer_ids)
            )
        )
        .mappings()
        .all()
    )
    skill_rows = (
        connection.execute(
            select(skills.c.offer_id, skills.c.skill, skills.c.kind).where(
                skills.c.offer_id.in_(offer_ids)
            )
        )
        .mappings()
        .all()
    )
    skills_by_offer = defaultdict(list)
    for row in skill_rows:
        skills_by_offer[row["offer_id"]].append(dict(row))

    connection.execute(
        delete(offer_instruments).where(offer_instruments.c.offer_id.in_(offer_ids))
    )
    links = []
    for offer in offer_rows:
        base_tickers = {
            ticker
            for _, ticker, rules in instrument_rules
            if _matches(
                {key: value for key, value in rules.items() if key != "include"},
                offer,
                skills_by_offer[offer["id"]],
                set(),
            )
        }
        for instrument_id, _, rules in instrument_rules:
            if _matches(rules, offer, skills_by_offer[offer["id"]], base_tickers):
                links.append({"offer_id": offer["id"], "instrument_id": instrument_id})
    if links:
        connection.execute(insert(offer_instruments), links)


def record_intraday_metrics(
    connection,
    timestamp: datetime,
    new_offer_ids: set[str],
    closed_offer_ids: set[str],
) -> int:
    instrument_rows = (
        connection.execute(select(instruments).where(instruments.c.visible.is_(True)))
        .mappings()
        .all()
    )
    offer_rows = (
        connection.execute(
            select(
                offers.c.id, offers.c.title, offers.c.dedupe_key, offers.c.seniority
            ).where(offers.c.closed_at.is_(None))
        )
        .mappings()
        .all()
    )
    offers_by_id = {row["id"]: dict(row) for row in offer_rows}
    changed_ids = new_offer_ids | closed_offer_ids
    # Links for long-closed offers are never used here; do not ship the whole
    # link table every hour. Just-closed offers are kept for closed counts.
    link_rows = connection.execute(
        select(offer_instruments.c.offer_id, offer_instruments.c.instrument_id)
        .join(offers, offers.c.id == offer_instruments.c.offer_id)
        .where((offers.c.closed_at.is_(None)) | (offers.c.id.in_(changed_ids)))
    ).all()
    offers_by_instrument = defaultdict(list)
    for offer_id, instrument_id in link_rows:
        offer = offers_by_id.get(offer_id)
        if offer is not None:
            offers_by_instrument[instrument_id].append(offer)
    salaries_by_offer = defaultdict(list)
    salary_rows = (
        connection.execute(
            select(
                salaries.c.offer_id,
                salaries.c.contract,
                salaries.c.gross_net,
                salaries.c.min_pln_month,
                salaries.c.max_pln_month,
            ).where(salaries.c.offer_id.in_(offers_by_id))
        )
        .mappings()
        .all()
        if offers_by_id
        else []
    )
    for row in salary_rows:
        salaries_by_offer[row["offer_id"]].append(dict(row))

    instrument_by_id = {row["id"]: row for row in instrument_rows}
    skills_by_offer = defaultdict(list)
    skill_offer_ids = set(offers_by_id) | changed_ids
    skill_rows = (
        connection.execute(
            select(skills.c.offer_id, skills.c.skill).where(
                skills.c.offer_id.in_(skill_offer_ids)
            )
        )
        .mappings()
        .all()
        if skill_offer_ids
        else []
    )
    for row in skill_rows:
        skills_by_offer[row["offer_id"]].append(dict(row))
    offers_by_id_all = (
        connection.execute(
            select(offers.c.id, offers.c.title, offers.c.seniority).where(
                offers.c.id.in_(changed_ids)
            )
        )
        .mappings()
        .all()
        if changed_ids
        else []
    )
    id_to_instrument_ids = defaultdict(set)
    for offer_id, instrument_id in link_rows:
        id_to_instrument_ids[offer_id].add(instrument_id)
    new_by_instrument = defaultdict(list)
    closed_by_instrument = defaultdict(list)
    for offer in offers_by_id_all:
        for instrument_id in id_to_instrument_ids[offer["id"]]:
            if offer["id"] in new_offer_ids:
                new_by_instrument[instrument_id].append(dict(offer))
            if offer["id"] in closed_offer_ids:
                closed_by_instrument[instrument_id].append(dict(offer))

    output = []
    for instrument_id, instrument in instrument_by_id.items():
        matched = offers_by_instrument[instrument_id]
        unique_by_key = {}
        for offer in matched:
            unique_by_key.setdefault(offer["dedupe_key"], offer)
        unique = list(unique_by_key.values())
        segments = {"all": unique}
        segments.update(
            {
                level: [row for row in unique if row["seniority"] == level]
                for level in LEVELS
            }
        )
        if instrument["ticker"] == "AI":
            segments.update(
                {
                    f"direction:{direction}": [
                        offer
                        for offer in unique
                        if matches_ai_segment(
                            offer,
                            skills_by_offer[offer["id"]],
                            f"direction:{direction}",
                        )
                    ]
                    for direction in AI_DIRECTIONS
                }
            )
        for segment, subset in segments.items():

            def matches_segment(offer):
                if segment == "all":
                    return True
                if segment in LEVELS:
                    return offer["seniority"] == segment
                return matches_ai_segment(offer, skills_by_offer[offer["id"]], segment)

            subset_ids = {row["id"] for row in subset}
            disclosed = sum(
                bool(salaries_by_offer[offer_id]) for offer_id in subset_ids
            )
            salary_values = {}
            for offer_id in subset_ids:
                offer = offers_by_id[offer_id]
                for salary in salaries_by_offer[offer_id]:
                    if (
                        salary["contract"] == "b2b"
                        and salary["gross_net"] == "net_plus_vat"
                    ):
                        low, high = salary["min_pln_month"], salary["max_pln_month"]
                        value = (
                            (float(low) + float(high)) / 2
                            if low is not None and high is not None
                            else float(low if low is not None else high)
                            if low is not None or high is not None
                            else None
                        )
                        if value is not None:
                            salary_values.setdefault(offer["dedupe_key"], value)
            new_count = sum(
                matches_segment(offer) for offer in new_by_instrument[instrument_id]
            )
            closed_count = sum(
                matches_segment(offer) for offer in closed_by_instrument[instrument_id]
            )
            ads_count = sum(matches_segment(offer) for offer in matched)
            records = (
                ("active", float(len(subset)), len(subset)),
                ("ads", float(ads_count), ads_count),
                ("new", float(new_count), new_count),
                ("closed", float(closed_count), closed_count),
                (
                    "salary_disclosed_share",
                    disclosed * 100 / len(subset) if subset else 0.0,
                    len(subset),
                ),
                (
                    "salary_b2b_month",
                    median(salary_values.values()) if salary_values else None,
                    len(salary_values),
                ),
            )
            output.extend(
                {
                    "ts": timestamp,
                    "instrument_id": instrument["id"],
                    "metric": metric,
                    "segment": segment,
                    "value": value,
                    "n": count,
                }
                for metric, value, count in records
                if value is not None
            )
    if output:
        connection.execute(insert(intraday_metrics), output)
    return len(output)
