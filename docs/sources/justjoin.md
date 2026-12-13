# Just Join IT

## JSON API

The collector uses the same JSON endpoints as the Just Join IT candidate
interface. It does not read HTML job cards.

- Category counts: `GET https://justjoin.it/api/candidate-api/offers/categories/count`
- Offers: `GET https://justjoin.it/api/candidate-api/offers`

The category request accepts the sort parameters
`sortBy=publishedAt&orderBy=descending`. The offers request uses:

| Parameter | Meaning |
|---|---|
| `categories` | Category key returned by the category-count endpoint |
| `from` | Offset cursor; start at `0` and continue with `meta.next.cursor` |
| `itemsCount` | Page size; the collector requests `1000` |
| `sortBy` | `publishedAt` |
| `orderBy` | `descending` |

Each response contains `data` and `meta`. `meta.totalItems` is the category
total, `meta.from` echoes the requested offset, and `meta.next.cursor` is the
next offset (absent at the end). The collector walks every returned category
and every cursor page, waits 1.2 seconds before each API request, and
deduplicates offers by their JSON `slug` because an offer can be listed in
multiple categories. A full category-count response and a representative real
offers response are kept in `tests/fixtures/justjoin/sample.json`.

The inspected category endpoint returned 26 categories, whose counts summed
to 20,665 category listings; deduplication yielded 11,457 unique slugs in the
corresponding complete collection. These are observations, not API guarantees:
the live listing changes continuously.

## Fields used

The list response provides the values needed by the collector:

- identity and display: `slug`, `title`, `companyName`;
- level and work mode: `experienceLevel`, `workplaceType`;
- location: `city`, `latitude`, `longitude`, and `locations[]` (including
  city and coordinates when present);
- pay and contract: `employmentTypes[]` with `type`, `from`, `to`,
  `fromPerUnit`, `toPerUnit`, `currency`, `unit`, `gross`, and
  `currencySource`;
- skills: `requiredSkills[]` and `niceToHaveSkills[]`, each with `name` and
  sometimes `level`;
- languages: `languages[]` with `code` and `level`;
- category metadata: `category.key`.

The collector uses the JSON values directly. Missing country is not assumed to
be Poland: known Polish city names or coordinates inside the Polish boundary
identify Polish locations; explicit foreign countries and out-of-country
coordinates remain foreign. The list endpoint does not consistently provide
an ad-language field, so `ad_language` remains `unknown` unless a future
source response supplies it.

Non-PLN original salary amounts are converted with the NBP Table A rate for the
collection date; Just Join IT's alternate-currency display entries are not
stored as separate salary bands.

## Example request

```text
GET /api/candidate-api/offers?categories=python&from=0&itemsCount=1000&sortBy=publishedAt&orderBy=descending
```

Example response shape (the fixture contains the unmodified response):

```json
{
  "data": [
    {
      "slug": "example-job",
      "title": "Example Engineer",
      "companyName": "Example",
      "experienceLevel": "mid",
      "workplaceType": "hybrid",
      "city": "Warszawa",
      "employmentTypes": [],
      "requiredSkills": [],
      "niceToHaveSkills": [],
      "languages": []
    }
  ],
  "meta": {
    "from": 0,
    "totalItems": 1,
    "next": null
  }
}
```
