import re
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def _companies() -> dict:
    path = ROOT / "config" / "companies.yaml"
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def _company_key(value: str) -> str:
    clean = value.casefold()
    clean = re.sub(
        r"(?:\s+|[,.-])*(?:sp\s*\.?\s*z\s*\.?\s*o\s*\.?\s*o\s*\.?|"
        r"s\s*\.?\s*a\s*\.?|sp\s*\.?\s*k\s*\.?|"
        r"limited|ltd\.?|inc\.?|llc|gmbh|s\.r\.o\.?)$",
        "",
        clean,
    )
    return re.sub(r"[^a-z0-9]+", "", clean)


def classify_company(company: str, description: str = "") -> str:
    companies = _companies() or {}
    company_key = _company_key(company)
    direct = next(
        (
            company_type
            for name, company_type in companies.items()
            if _company_key(name) == company_key
        ),
        None,
    )
    if direct:
        return direct
    text = (company + " " + description).lower()
    if any(
        word in text
        for word in ("dla naszego klienta", "on behalf of our client", "agency")
    ):
        return "agency"
    if any(
        word in text
        for word in ("software house", "projekty dla klientów", "projects for clients")
    ):
        return "outsource"
    if any(word in text for word in ("nasz produkt", "our product")):
        return "product"
    return "unknown"
