import re
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    aliases_path = ROOT / "config" / "skill_aliases.yaml"
    aliases = yaml.safe_load(aliases_path.read_text()) if aliases_path.exists() else {}
    return aliases or {}


def normalize_skill(raw: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw.strip())
    return _aliases().get(cleaned, cleaned)
