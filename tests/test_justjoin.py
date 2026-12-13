import json
from pathlib import Path

import httpx

from job_radar.normalize.contract import normalize_contract
from job_radar.normalize.seniority import normalize_seniority
from job_radar.sources.justjoin import JustJoinSource


def test_justjoin_fixture_contains_real_api_offers() -> None:
    fixture = Path(__file__).parent / "fixtures/justjoin/sample.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    assert len(payload["data"]) == 20
    raw_offer = payload["data"][0]
    offer = JustJoinSource(sleeper=lambda _: None)._parse_offer(raw_offer)
    assert offer.title == raw_offer["title"]
    assert offer.company == raw_offer["companyName"]
    assert offer.url == f"https://justjoin.it/job-offer/{raw_offer['slug']}"
    assert offer.published_at is not None
    assert offer.seniority == "senior"
    assert normalize_seniority(offer.seniority, offer.title) == "senior"
    assert normalize_contract(offer.salaries[0]["type"]) == "b2b"
    assert offer.skills[0]["level"] == raw_offer["requiredSkills"][0]["level"]
    assert offer.skills[0]["group"] == raw_offer["requiredSkills"][0]["group"]

    language_offer = JustJoinSource(sleeper=lambda _: None)._parse_offer(
        payload["data"][1]
    )
    assert language_offer.languages == [{"code": "en", "level": "C1"}]
    grouped_language_offer = JustJoinSource(sleeper=lambda _: None)._parse_offer(
        next(
            item
            for item in payload["data"]
            if any(
                skill.get("group") == "languages"
                for skill in item.get("requiredSkills", [])
            )
        )
    )
    assert {"code": "German", "level": 1} in grouped_language_offer.languages
    assert all(
        skill.get("group") != "languages" for skill in grouped_language_offer.skills
    )


def test_justjoin_fetches_all_pages_from_json_api() -> None:
    first_offer = {
        "slug": "one-python-developer",
        "title": "Python Developer",
        "companyName": "One",
        "experienceLevel": "junior",
        "workplaceType": "remote",
        "locations": [{"city": "Warszawa"}],
        "employmentTypes": [],
        "requiredSkills": [{"name": "Python"}],
        "niceToHaveSkills": [],
        "languages": ["en"],
    }
    second_offer = {
        **first_offer,
        "slug": "two-python-developer",
        "companyName": "Two",
    }
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/offers/categories/count"):
            return httpx.Response(200, json=[{"key": "python", "count": 2}])
        offset = int(request.url.params["from"])
        item = first_offer if offset == 0 else second_offer
        next_cursor = offset + 1
        return httpx.Response(
            200,
            json={
                "data": [item],
                "meta": {
                    "from": offset,
                    "totalItems": 2,
                    "prev": {"cursor": None if offset == 0 else 0, "itemsCount": 1},
                    "next": {"cursor": next_cursor, "itemsCount": 1},
                },
            },
        )

    delays = []
    client = httpx.Client(transport=httpx.MockTransport(handler))
    offers = JustJoinSource(client=client, sleeper=delays.append).fetch()

    assert [offer.external_id for offer in offers] == [
        "one-python-developer",
        "two-python-developer",
    ]
    assert [request.url.params["from"] for request in requests[1:]] == ["0", "1"]
    assert all(request.url.params["categories"] == "python" for request in requests[1:])
    assert delays == [1.2, 1.2, 1.2]
    client.close()
