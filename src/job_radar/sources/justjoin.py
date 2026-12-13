import json
import re

import httpx

from job_radar.models import RawOffer
from job_radar.sources.base import Source


class JustJoinSource(Source):
    name = "justjoin"
    base_url = "https://justjoin.it"

    def fetch(self) -> list[RawOffer]:
        response = httpx.get(
            self.base_url,
            headers={"User-Agent": "job-radar/0.1 (local IT vacancy analysis)"},
            timeout=30,
            follow_redirects=True,
        )
        response.raise_for_status()
        html = response.text
        offers = []
        seen = set()
        item_matches = re.findall(
            r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
            html,
            re.DOTALL,
        )
        hrefs = []
        for match in item_matches:
            try:
                payload = json.loads(match)
            except json.JSONDecodeError:
                continue
            items = (
                payload.get("itemListElement", []) if isinstance(payload, dict) else []
            )
            for item in items:
                url = item.get("url")
                name = item.get("name")
                if url and name:
                    href = url.replace(self.base_url, "")
                    hrefs.append((href, name))
        if not hrefs:
            hrefs = [
                (href, "") for href in re.findall(r'href="(/job-offer/[^"]+)"', html)
            ]
        if not hrefs:
            absolute_urls = re.findall(
                r"https://justjoin\.it(/job-offer/[A-Za-z0-9_!~*'().;&=+$,%#@/?:-]+)",
                html,
            )
            hrefs = [(href.rstrip('\\"'), "") for href in absolute_urls]
        for href, parsed_title in hrefs:
            if href in seen:
                continue
            seen.add(href)
            slug = href.rsplit("/", 1)[-1]
            title_match = re.search(
                r'<a[^>]+href="' + re.escape(href) + r'"[^>]*>([^<]+)', html
            )
            title = parsed_title or (
                title_match.group(1).strip() if title_match else slug.replace("-", " ")
            )
            parts = slug.split("-")
            company = parts[0] if parts else "unknown"
            offers.append(
                RawOffer(
                    external_id=slug,
                    source=self.name,
                    url=self.base_url + href,
                    title=title,
                    company=company,
                )
            )
        if not offers:
            raise RuntimeError("JustJoin HTML format changed: no offer cards found")
        return offers
