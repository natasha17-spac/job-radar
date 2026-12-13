import time
from collections.abc import Callable
from datetime import datetime

import httpx

from job_radar.models import RawOffer
from job_radar.sources.base import Source


class JustJoinSource(Source):
    name = "justjoin"
    base_url = "https://justjoin.it"
    api_url = f"{base_url}/api/candidate-api"
    page_size = 1000
    request_delay = 1.2

    def __init__(
        self,
        client: httpx.Client | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client
        self.sleeper = sleeper

    def fetch(self) -> list[RawOffer]:
        owns_client = self.client is None
        client = self.client or httpx.Client(
            headers={"User-Agent": "job-radar/1.0 (personal research)"},
            timeout=30,
            follow_redirects=True,
        )
        try:
            categories = self._get_json(
                client,
                "/offers/categories/count",
                {"sortBy": "publishedAt", "orderBy": "descending"},
            )
            if not isinstance(categories, list):
                raise TypeError("JustJoin categories response is not a JSON list")

            offers_by_slug: dict[str, RawOffer] = {}
            for category in categories:
                if not isinstance(category, dict) or not category.get("key"):
                    raise RuntimeError("JustJoin returned a category without a key")
                category_key = str(category["key"])
                offset = 0
                while True:
                    payload = self._get_json(
                        client,
                        "/offers",
                        {
                            "categories": category_key,
                            "from": offset,
                            "itemsCount": self.page_size,
                            "sortBy": "publishedAt",
                            "orderBy": "descending",
                        },
                    )
                    page, total, next_offset = self._parse_page(payload, offset)
                    for item in page:
                        offer = self._parse_offer(item)
                        offers_by_slug.setdefault(offer.external_id, offer)
                    if next_offset is None or next_offset >= total:
                        break
                    if next_offset <= offset:
                        raise RuntimeError(
                            f"JustJoin pagination did not advance for {category_key}"
                        )
                    offset = next_offset

            if not offers_by_slug:
                raise RuntimeError("JustJoin returned no offers across all categories")
            return list(offers_by_slug.values())
        finally:
            if owns_client:
                client.close()

    def _get_json(
        self,
        client: httpx.Client,
        path: str,
        params: dict[str, str | int],
    ) -> object:
        self.sleeper(self.request_delay)
        response = client.get(f"{self.api_url}{path}", params=params)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _parse_page(payload: object, offset: int) -> tuple[list[dict], int, int | None]:
        if not isinstance(payload, dict):
            raise TypeError("JustJoin offers response is not a JSON object")
        data = payload.get("data")
        meta = payload.get("meta")
        if not isinstance(data, list) or not isinstance(meta, dict):
            raise TypeError("JustJoin offers response is missing data or meta")
        if not isinstance(meta.get("totalItems"), int) or not isinstance(
            meta.get("from"), int
        ):
            raise TypeError("JustJoin offers response has invalid pagination metadata")
        if meta["from"] != offset:
            raise RuntimeError(
                f"JustJoin returned offset {meta['from']} while requesting {offset}"
            )
        if any(not isinstance(item, dict) for item in data):
            raise RuntimeError("JustJoin offers response contains a non-object offer")

        next_page = meta.get("next")
        next_offset = next_page.get("cursor") if isinstance(next_page, dict) else None
        if next_offset is not None and not isinstance(next_offset, int):
            raise RuntimeError("JustJoin offers response has an invalid next cursor")
        if data and next_offset is None and offset + len(data) < meta["totalItems"]:
            raise RuntimeError("JustJoin offers response ended before all pages")
        return data, meta["totalItems"], next_offset

    def _parse_offer(self, item: dict) -> RawOffer:
        slug = item.get("slug")
        if not isinstance(slug, str) or not slug:
            raise RuntimeError("JustJoin offer is missing its JSON slug")

        locations = item.get("locations")
        if not isinstance(locations, list):
            locations = []
        locations = [location for location in locations if isinstance(location, dict)]
        city = item.get("city") or next(
            (location.get("city") for location in locations if location.get("city")),
            "",
        )

        employment_types = item.get("employmentTypes")
        if not isinstance(employment_types, list):
            employment_types = []
        languages = item.get("languages")
        normalized_languages = (
            [
                {"code": language["code"], "level": language.get("level") or "unknown"}
                for language in languages
                if isinstance(language, dict) and isinstance(language.get("code"), str)
            ]
            if isinstance(languages, list)
            else []
        )
        skills = []
        for field, kind in (
            ("requiredSkills", "required"),
            ("niceToHaveSkills", "nice"),
        ):
            raw_skills = item.get(field)
            if isinstance(raw_skills, list):
                for skill in raw_skills:
                    if not isinstance(skill, dict) or not isinstance(
                        skill.get("name"), str
                    ):
                        continue
                    if str(skill.get("group") or "").casefold() == "languages":
                        normalized_languages.append(
                            {
                                "code": skill["name"],
                                "level": skill.get("level") or "unknown",
                            }
                        )
                    else:
                        skills.append(
                            {
                                "name": skill["name"],
                                "kind": kind,
                                "level": skill.get("level"),
                                "group": skill.get("group"),
                            }
                        )
        published_raw = item.get("publishedAt")
        try:
            published_at = (
                datetime.fromisoformat(str(published_raw).replace("Z", "+00:00")).date()
                if published_raw
                else None
            )
        except ValueError as exc:
            raise RuntimeError(
                f"JustJoin offer {slug} has invalid publishedAt: {published_raw!r}"
            ) from exc
        category = item.get("category")
        category_key = (
            category.get("key") if isinstance(category, dict) else None
        )
        return RawOffer(
            external_id=slug,
            source=self.name,
            url=f"{self.base_url}/job-offer/{slug}",
            title=str(item.get("title") or "unknown"),
            company=str(item.get("companyName") or "unknown"),
            seniority=str(item.get("experienceLevel") or "unknown"),
            work_mode=str(item.get("workplaceType") or "unknown"),
            language_of_ad="unknown",
            category=str(category_key) if category_key else "unknown",
            published_at=published_at,
            city=str(city or ""),
            locations=locations or ([{"city": city}] if city else []),
            languages=normalized_languages,
            salaries=[entry for entry in employment_types if isinstance(entry, dict)],
            skills=skills,
        )
