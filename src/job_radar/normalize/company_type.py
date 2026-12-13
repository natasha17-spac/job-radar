from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def _companies() -> dict:
    path = ROOT / "config" / "companies.yaml"
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def classify_company(company: str, description: str = "") -> str:
    companies = _companies() or {}
    direct = companies.get(company)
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
