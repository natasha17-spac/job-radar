import re


def normalize_seniority(value: str | None = None, title: str = "") -> str:
    if value:
        text = value.lower()
        for name in ("junior", "mid", "regular", "senior", "lead", "principal", "head"):
            if name in text:
                if name == "regular":
                    return "mid"
                if name in ("lead", "principal", "head"):
                    return "lead"
                return name
    title_lower = title.lower()
    for name in ("junior", "mid", "regular", "senior", "lead", "principal", "head"):
        if re.search(rf"\b{name}\b", title_lower):
            if name == "regular":
                return "mid"
            if name in ("lead", "principal", "head"):
                return "lead"
            return name
    return "unknown"
