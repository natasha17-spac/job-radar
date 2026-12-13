import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def normalize_skill(raw: str) -> str:
    aliases_path = ROOT / "config" / "skill_aliases.yaml"
    aliases = yaml.safe_load(aliases_path.read_text()) if aliases_path.exists() else {}
    aliases = aliases or {}
    cleaned = re.sub(r"\s+", " ", raw.strip())
    return aliases.get(cleaned, cleaned)
