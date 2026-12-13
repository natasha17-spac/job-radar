import json
from pathlib import Path

from job_radar.normalize.contract import normalize_contract
from job_radar.normalize.seniority import normalize_seniority


def test_justjoin_fixture_normalizes() -> None:
    fixture = Path(__file__).parent / "fixtures/justjoin/sample.json"
    offers = json.loads(fixture.read_text())
    offer = offers[0]
    assert normalize_seniority(title=offer["title"]) == "senior"
    assert normalize_contract(offer["employment_types"][0]["type"]) == "b2b"
