import re
from collections.abc import Iterable


def normalize_contract(value: str | Iterable[str] | None) -> str:
    if not value:
        return "unknown"

    values = [value] if isinstance(value, str) else list(value)
    if any(not isinstance(item, str) for item in values):
        return "unknown"
    text = ", ".join(item.strip() for item in values if item.strip()).lower()
    if "any" in text:
        return "any"

    contracts = set()
    for token in re.split(r"[,;/|]", text):
        token = token.strip()
        if "b2b" in token:
            contracts.add("b2b")
        elif "uop" in token or "umowa o pracę" in token or "permanent" in token:
            contracts.add("uop")
        elif "zlecenie" in token or "mandate" in token:
            contracts.add("zlecenie")
        elif "dzieło" in token or "dzielo" in token:
            contracts.add("dzielo")
        elif token:
            contracts.add("unknown")

    known_contracts = contracts - {"unknown"}
    if len(contracts) > 1:
        return "any"
    if len(known_contracts) == 1 and "unknown" not in contracts:
        return next(iter(known_contracts))
    return "unknown"
