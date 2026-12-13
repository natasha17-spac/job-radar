from job_radar.cli import _normalized_contracts
from job_radar.models import RawOffer
from job_radar.web.app import _contract_group


def _offer(salaries: list[dict]) -> RawOffer:
    return RawOffer(
        external_id="1",
        source="justjoin",
        url="https://justjoin.it/job-offer/1",
        title="QA Engineer",
        company="Example",
        salaries=salaries,
    )


def test_contract_types_are_kept_without_salary_and_conversions_are_ignored() -> None:
    offer = _offer(
        [
            {
                "type": "permanent",
                "from": None,
                "to": None,
                "currencySource": "original",
            },
            {"type": "b2b", "from": None, "to": None, "currencySource": "original"},
            {
                "type": "mandate_contract",
                "from": 1,
                "to": 2,
                "currencySource": "conversion",
            },
        ]
    )
    assert _normalized_contracts(offer) == ["b2b", "uop"]


def test_each_offer_falls_into_exactly_one_contract_group() -> None:
    assert _contract_group(set()) == "unknown"
    assert _contract_group({"b2b"}) == "b2b"
    assert _contract_group({"uop"}) == "uop"
    assert _contract_group({"b2b", "uop"}) == "b2b_or_uop"
    assert _contract_group({"b2b", "uop", "zlecenie"}) == "b2b_or_uop"
    assert _contract_group({"any"}) == "b2b_or_uop"
    assert _contract_group({"zlecenie"}) == "other"
    assert _contract_group({"b2b", "zlecenie"}) == "other"


def test_new_offers_need_a_full_week_of_collection_history() -> None:
    from datetime import date

    from job_radar.web.app import _new_offers_7d

    rows = [{"first_seen": date(2026, 12, 1)}, {"first_seen": date(2026, 12, 10)}]
    early = _new_offers_7d(rows, date(2026, 12, 1), date(2026, 12, 5))
    assert early == {
        "value": None,
        "history_start": "2026-12-01",
        "ready_on": "2026-12-08",
    }
    ready = _new_offers_7d(rows, date(2026, 12, 1), date(2026, 12, 12))
    assert ready["value"] == 1
