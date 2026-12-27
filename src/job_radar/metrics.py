import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from sqlalchemy import delete, insert, select

from job_radar.ai_directions import AI_DIRECTIONS, matches_ai_segment
from job_radar.schema import (
    daily_metrics,
    instruments,
    offer_instruments,
    offer_languages,
    offers,
    salaries,
    skills,
)

LEVELS = ("junior", "mid", "senior", "lead")
METRICS = (
    "active",
    "ads",
    "salary_b2b_month",
    "salary_b2b_hour",
    "salary_uop_month",
    "salary_disclosed_share",
    "junior_share",
    "remote_share",
    "agency_share",
)


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold()).strip()


def _has_phrase(title: str, phrase: str) -> bool:
    pattern = rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])"
    return re.search(pattern, title) is not None


def _matches(instrument_rules, offer, offer_skills, included) -> bool:
    rules = instrument_rules
    title = _norm(offer["title"])
    required_only = rules.get("skills_kind") == "required"
    skill_names = {
        _norm(skill["skill"])
        for skill in offer_skills
        if not required_only or skill.get("kind") == "required"
    }
    include_match = any(ticker in included for ticker in rules.get("include", []))
    skill_any = {_norm(value) for value in rules.get("skills_any", [])}
    skill_all = {_norm(value) for value in rules.get("skills_all", [])}
    title_any = [_norm(value) for value in rules.get("title_any", [])]
    title_none = [_norm(value) for value in rules.get("title_none", [])]
    categories_any = {_norm(value) for value in rules.get("categories_any", [])}
    has_skill_any = bool(skill_any & skill_names)
    has_skill_all = bool(skill_all) and skill_all <= skill_names
    has_title = any(_has_phrase(title, value) for value in title_any)
    has_category = _norm(offer.get("category") or "unknown") in categories_any

    criteria = []
    if skill_any:
        criteria.append(has_skill_any)
    if skill_all:
        criteria.append(has_skill_all)
    if title_any:
        criteria.append(has_title)
    if categories_any:
        criteria.append(has_category)
    if title_none and any(_has_phrase(title, value) for value in title_none):
        return False
    if include_match:
        criteria.append(include_match)
    if not criteria:
        return True
    return any(criteria) if rules.get("match", "any") == "any" else all(criteria)


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _metric_row(day, ticker, metric, segment, values, n=None, percentiles=False):
    numbers = [float(value) for value in values if value is not None]
    if percentiles:
        return {
            "date": day,
            "instrument_id": ticker,
            "metric": metric,
            "segment": segment,
            "value": median(numbers) if numbers else 0.0,
            "p10": _percentile(numbers, 0.10),
            "p25": _percentile(numbers, 0.25),
            "p75": _percentile(numbers, 0.75),
            "p90": _percentile(numbers, 0.90),
            "n": len(numbers) if n is None else n,
        }
    return {
        "date": day,
        "instrument_id": ticker,
        "metric": metric,
        "segment": segment,
        "value": median(numbers) if numbers else 0.0,
        "p10": None,
        "p25": None,
        "p75": None,
        "p90": None,
        "n": len(numbers) if n is None else n,
    }


def recompute_daily_metrics(
    connection, day: date, history_days: int = 60, relink: bool = True
) -> int:
    """Rebuild today's market aggregates and active-only publication estimates."""
    instrument_rows = (
        connection.execute(
            select(instruments)
            .where(instruments.c.visible.is_(True))
            .order_by(instruments.c.position)
        )
        .mappings()
        .all()
    )
    open_ids = select(offers.c.id).where(
        offers.c.source == "justjoin", offers.c.closed_at.is_(None)
    )
    # Only columns matching and metrics read; whole-row selects ship url,
    # company and other unused text for every open offer on every run.
    offer_rows = (
        connection.execute(
            select(
                offers.c.id,
                offers.c.title,
                offers.c.category,
                offers.c.seniority,
                offers.c.work_mode,
                offers.c.company_type,
                offers.c.dedupe_key,
                offers.c.published_at,
            ).where(offers.c.id.in_(open_ids))
        )
        .mappings()
        .all()
    )
    offer_by_id = {row["id"]: dict(row) for row in offer_rows}
    skill_rows = (
        connection.execute(
            select(
                skills.c.offer_id, skills.c.skill, skills.c.kind, skills.c.category
            ).where(skills.c.offer_id.in_(open_ids))
        )
        .mappings()
        .all()
        if offer_by_id
        else []
    )
    skills_by_offer = defaultdict(list)
    for row in skill_rows:
        skills_by_offer[row["offer_id"]].append(dict(row))

    instrument_rules = []
    ticker_by_id = {}
    for row in instrument_rows:
        ticker = row["ticker"]
        ticker_by_id[row["id"]] = ticker
        instrument_rules.append((row["id"], ticker, json.loads(row["rules_json"])))
    matched = defaultdict(list)
    for row in offer_by_id.values():
        base_tickers = {
            ticker
            for instrument_id, ticker, rules in instrument_rules
            if _matches(
                {key: value for key, value in rules.items() if key != "include"},
                row,
                skills_by_offer[row["id"]],
                set(),
            )
        }
        for instrument_id, ticker, rules in instrument_rules:
            if _matches(rules, row, skills_by_offer[row["id"]], base_tickers):
                matched[ticker].append(row)

    if relink and offer_by_id:
        connection.execute(
            delete(offer_instruments).where(offer_instruments.c.offer_id.in_(open_ids))
        )
    for ticker, rows in matched.items() if relink else []:
        instrument_id = next(
            row["id"] for row in instrument_rows if row["ticker"] == ticker
        )
        links = [
            {"offer_id": row["id"], "instrument_id": instrument_id} for row in rows
        ]
        if links:
            connection.execute(insert(offer_instruments), links)

    salaries_by_offer = defaultdict(list)
    salary_rows = (
        connection.execute(
            select(
                salaries.c.offer_id,
                salaries.c.contract,
                salaries.c.gross_net,
                salaries.c.min_pln_month,
                salaries.c.max_pln_month,
                salaries.c.min_pln_hour,
                salaries.c.max_pln_hour,
            ).where(salaries.c.offer_id.in_(open_ids))
        )
        .mappings()
        .all()
        if offer_by_id
        else []
    )
    for row in salary_rows:
        salaries_by_offer[row["offer_id"]].append(dict(row))
    languages_by_offer = defaultdict(set)
    language_rows = (
        connection.execute(
            select(offer_languages.c.offer_id, offer_languages.c.language).where(
                offer_languages.c.offer_id.in_(open_ids)
            )
        ).all()
        if offer_by_id
        else []
    )
    for offer_id, language in language_rows:
        languages_by_offer[offer_id].add(language)

    output = []
    start = day - timedelta(days=history_days - 1)
    for _, ticker, _ in instrument_rules:
        rows = matched[ticker]
        unique_by_key = {}
        for row in rows:
            unique_by_key.setdefault(row["dedupe_key"], row)
        unique = list(unique_by_key.values())
        segments = {"all": unique}
        segments.update(
            {
                level: [row for row in unique if row["seniority"] == level]
                for level in LEVELS
            }
        )
        if ticker == "AI":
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
            output.append(
                _metric_row(day, ticker, "active", segment, [], n=len(subset))
            )
            output[-1]["value"] = float(len(subset))
            output.append(
                _metric_row(
                    day,
                    ticker,
                    "ads",
                    segment,
                    [],
                    n=len(rows)
                    if segment == "all"
                    else sum(row["seniority"] == segment for row in rows),
                )
            )
            output[-1]["value"] = float(output[-1]["n"])
            denominator = len(subset)
            if not denominator:
                ratio = 0.0
                junior = remote = agency = disclosed = 0
            else:
                junior = sum(row["seniority"] == "junior" for row in subset)
                remote = sum(row["work_mode"] == "remote" for row in subset)
                agency = sum(row["company_type"] == "agency" for row in subset)
                disclosed = sum(any(salaries_by_offer[offer["id"]]) for offer in subset)
                ratio = 100 / denominator
            output.extend(
                [
                    _metric_row(
                        day,
                        ticker,
                        "salary_disclosed_share",
                        segment,
                        [],
                        n=denominator,
                    ),
                    _metric_row(
                        day, ticker, "remote_share", segment, [], n=denominator
                    ),
                    _metric_row(
                        day, ticker, "agency_share", segment, [], n=denominator
                    ),
                ]
            )
            output[-3]["value"] = disclosed * ratio if denominator else 0.0
            output[-2]["value"] = remote * ratio if denominator else 0.0
            output[-1]["value"] = agency * ratio if denominator else 0.0
            if segment == "all":
                output.append(
                    _metric_row(day, ticker, "junior_share", segment, [], n=denominator)
                )
                output[-1]["value"] = junior * ratio if denominator else 0.0

            for metric, contract, gross_net, value_key in (
                ("salary_b2b_month", "b2b", "net_plus_vat", "min_pln_month"),
                ("salary_b2b_hour", "b2b", "net_plus_vat", "min_pln_hour"),
                ("salary_uop_month", "uop", "gross", "min_pln_month"),
            ):
                values_by_unique = {}
                for offer in subset:
                    for salary in salaries_by_offer[offer["id"]]:
                        if (
                            salary["contract"] == contract
                            and salary["gross_net"] == gross_net
                        ):
                            low = salary[value_key]
                            high_key = (
                                "max_pln_month"
                                if value_key == "min_pln_month"
                                else "max_pln_hour"
                            )
                            high = salary[high_key]
                            values_by_unique.setdefault(
                                offer["dedupe_key"],
                                (float(low) + float(high)) / 2
                                if low is not None and high is not None
                                else float(low if low is not None else high),
                            )
                output.append(
                    _metric_row(
                        day,
                        ticker,
                        metric,
                        segment,
                        list(values_by_unique.values()),
                        percentiles=True,
                    )
                )

        skill_counts = Counter()
        language_counts = Counter()
        for offer in unique:
            for skill in skills_by_offer[offer["id"]]:
                if skill["category"] in {"technical", "soft"}:
                    skill_counts[(skill["skill"], skill["kind"])] += 1
            for language in languages_by_offer[offer["id"]]:
                language_counts[language] += 1
        total = len(unique)
        top_skills = sorted(
            skill_counts,
            key=lambda key: (-skill_counts[key], key[0], key[1]),
        )[:30]
        for skill, kind in top_skills:
            denominator = len(
                {
                    offer["dedupe_key"]
                    for offer in unique
                    if any(
                        item["skill"] == skill
                        and item["kind"] == kind
                        and item["category"] in {"technical", "soft"}
                        for item in skills_by_offer[offer["id"]]
                    )
                }
            )
            metric_name = f"skill_share:{skill}:{kind}"
            output.append(
                {
                    **_metric_row(day, ticker, metric_name, "all", [], n=total),
                    "value": denominator * 100 / total if total else 0.0,
                }
            )
        for language, count in language_counts.items():
            output.append(
                {
                    **_metric_row(
                        day, ticker, f"lang_share:{language}", "all", [], n=total
                    ),
                    "value": count * 100 / total if total else 0.0,
                }
            )

        by_day = Counter(
            row["published_at"]
            for row in unique
            if row["published_at"] is not None and start <= row["published_at"] <= day
        )
        for offset in range(history_days):
            published_day = start + timedelta(days=offset)
            output.append(
                {
                    **_metric_row(
                        published_day,
                        ticker,
                        "new_published_approx",
                        "all",
                        [],
                        n=by_day[published_day],
                    ),
                    "value": float(by_day[published_day]),
                }
            )

    instrument_ids = [row["id"] for row in instrument_rows]
    if instrument_ids:
        connection.execute(
            delete(daily_metrics).where(
                daily_metrics.c.instrument_id.in_(instrument_ids),
                daily_metrics.c.date == day,
            )
        )
        connection.execute(
            delete(daily_metrics).where(
                daily_metrics.c.instrument_id.in_(instrument_ids),
                daily_metrics.c.metric == "new_published_approx",
                daily_metrics.c.date >= start,
                daily_metrics.c.date <= day,
            )
        )
    if output:
        connection.execute(insert(daily_metrics), output)
    return len(output)
