from job_radar.normalize.contract import normalize_contract
from job_radar.normalize.dedupe import dedupe_key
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
