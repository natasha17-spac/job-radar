from job_radar.normalize.company_type import classify_company
from job_radar.normalize.contract import normalize_contract
from job_radar.normalize.dedupe import dedupe_key
from job_radar.normalize.location import normalize_location
from job_radar.normalize.salary import salary_to_monthly
from job_radar.normalize.seniority import normalize_seniority


def test_hourly_salary_to_month() -> None:
    month, hour = salary_to_monthly(100, "hour", "PLN", 1)
    assert month == 16800
    assert hour == 100


def test_currency_salary_conversion() -> None:
    month, hour = salary_to_monthly(100, "hour", "EUR", 4.5)
    assert month == 75600
    assert hour == 450


def test_any_contract() -> None:
    assert normalize_contract("B2B, Permanent") == "any"
    assert normalize_contract(["b2b", "permanent"]) == "any"
    assert normalize_contract("B2B") == "b2b"
    assert normalize_contract("Any") == "any"
    assert normalize_contract(None) == "unknown"


def test_multiple_contracts_without_separate_ranges_are_any() -> None:
    assert normalize_contract(["B2B", "UoP"]) == "any"


def test_location_inference_does_not_assume_foreign_cities_are_polish() -> None:
    assert normalize_location("Warszawa")["is_poland"] == 1
    assert (
        normalize_location("Prague", latitude=50.0755, longitude=14.4378)["is_poland"]
        == 0
    )
    assert (
        normalize_location("Unknown city", latitude=52.2297, longitude=21.0122)[
            "is_poland"
        ]
        == 1
    )


def test_company_suffix_is_normalized_before_type_lookup() -> None:
    assert classify_company("Scalo Sp. z o.o.") == "outsource"


def test_seniority_from_title() -> None:
    assert normalize_seniority(title="Senior Python Developer") == "senior"
    assert normalize_seniority(title="Junior QA") == "junior"
    assert normalize_seniority(title="Python Developer") == "unknown"
    assert normalize_seniority("intern") == "junior"
    assert normalize_seniority("manager") == "lead"


def test_monthly_salary_to_hour() -> None:
    month, hour = salary_to_monthly(16800, "month", "PLN", 1)
    assert month == 16800
    assert hour == 100


def test_dedupe_across_cities() -> None:
    assert dedupe_key("Acme", "Python Developer", (15000, 20000)) == (
        dedupe_key("ACME", "Python  Developer", (15000, 20000))
    )
