from functools import lru_cache
from pathlib import Path

import yaml


@lru_cache(maxsize=1)
def _rules() -> dict:
    path = Path(__file__).resolve().parents[3] / "config" / "groups.yaml"
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def offer_groups(title: str, skills: list[str], description: str = "") -> list[str]:
    rules = _rules()
    title_lower = title.lower()
    skill_set = {skill.lower() for skill in skills}
    matches = []
    for group, rule in (rules or {}).items():
        if group == "Go":
            if "go" in skill_set or "golang" in skill_set:
                matches.append(group)
            continue
        words = [word.lower() for word in rule.get("title_words", [])]
        required_skills = {skill.lower() for skill in rule.get("skills", [])}
        if (
            any(word in title_lower for word in words if word)
            or skill_set & required_skills
        ):
            matches.append(group)
    return matches
