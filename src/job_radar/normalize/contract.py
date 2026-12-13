def normalize_contract(value: str | None) -> str:
    if not value:
        return "unknown"
    text = value.lower()
    if "b2b" in text or "b2b" in text:
        return "b2b"
    if "uop" in text or "umowa o pracę" in text or "permanent" in text:
        return "uop"
    if "zlecenie" in text:
        return "zlecenie"
    if "dzieło" in text or "dzielo" in text:
        return "dzielo"
    if "any" in text or "," in text:
        return "any"
    return "unknown"
