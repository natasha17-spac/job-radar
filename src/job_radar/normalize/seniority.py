import re


def normalize_seniority(value: str | None = None, title: str = "") -> str:
    level_map = {
        "intern": "junior",
        "junior": "junior",
        "mid": "mid",
        "regular": "mid",
        "senior": "senior",
        "manager": "lead",
        "lead": "lead",
        "principal": "lead",
        "head": "lead",
        "c_level": "lead",
        "c-level": "lead",
    }
    if value:
        normalized = value.strip().lower()
        if normalized in level_map:
            return level_map[normalized]
        for name, level in level_map.items():
            if re.search(rf"\b{re.escape(name)}\b", normalized):
                return level
    title_lower = title.lower()
    for name, level in level_map.items():
        if re.search(rf"\b{re.escape(name)}\b", title_lower):
            return level
    return "unknown"
