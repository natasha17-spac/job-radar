from pathlib import Path

import yaml


def offer_groups(title: str, skills: list[str], description: str = "") -> list[str]:
    root = Path(__file__).resolve().parents[3]
    path = root / "config" / "groups.yaml"
    rules = yaml.safe_load(path.read_text()) if path.exists() else {}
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
        if any(word in title_lower for word in words if word):
            matches.append(group)
        elif skill_set & required_skills:
            matches.append(group)
    return matches
