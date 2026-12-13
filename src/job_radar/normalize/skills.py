import re
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]

NON_TECHNICAL_TYPES = frozenset({"language", "spoken_language", "management"})


def _key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


@lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    aliases_path = ROOT / "config" / "skill_aliases.yaml"
    aliases = yaml.safe_load(aliases_path.read_text()) if aliases_path.exists() else {}
    return {_key(source): target for source, target in (aliases or {}).items()}


@lru_cache(maxsize=1)
def skill_catalog() -> dict[str, dict]:
    catalog_path = ROOT / "config" / "skill_catalog.yaml"
    return yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def _catalog_index() -> tuple[dict[str, str], list[tuple[str, re.Pattern]]]:
    names = {}
    patterns = []
    for skill_type, definition in skill_catalog().items():
        for name in definition.get("names") or []:
            names.setdefault(_key(str(name)), skill_type)
        for phrase in definition.get("patterns") or []:
            patterns.append(
                (
                    skill_type,
                    re.compile(
                        rf"(?<![a-z0-9]){re.escape(_key(str(phrase)))}(?![a-z0-9])"
                    ),
                )
            )
    return names, patterns


def normalize_skill(raw: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw.strip())
    return _aliases().get(_key(cleaned), cleaned)


@lru_cache(maxsize=20000)
def classify_skill(skill: str) -> str:
    key = _key(skill)
    names, patterns = _catalog_index()
    if key in names:
        return names[key]
    for skill_type, pattern in patterns:
        if pattern.search(key):
            return skill_type
    return "other"


def skill_type_label(skill_type: str) -> str:
    if skill_type == "other":
        return "Другое"
    return skill_catalog().get(skill_type, {}).get("label", skill_type)
