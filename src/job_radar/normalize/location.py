import re
import unicodedata

_POLISH_CITIES = {
    "bialystok",
    "bielsko biala",
    "bydgoszcz",
    "gdansk",
    "gdynia",
    "gliwice",
    "katowice",
    "kielce",
    "krakow",
    "lodz",
    "lublin",
    "poznan",
    "rzeszow",
    "szczecin",
    "torun",
    "warsaw",
    "warszawa",
    "wroclaw",
    "zielona gora",
}

_POLAND_BORDER = (
    (18.9, 49.0),
    (22.8, 49.0),
    (24.1, 50.2),
    (23.6, 52.0),
    (23.5, 53.5),
    (22.8, 54.4),
    (19.65, 54.8),
    (18.0, 54.4),
    (14.2, 53.9),
    (14.1, 52.8),
    (14.7, 52.6),
    (15.0, 51.2),
    (16.0, 50.8),
    (16.4, 50.2),
    (17.6, 49.4),
)


def _city_key(city: str) -> str:
    value = unicodedata.normalize("NFKD", city.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _coordinates_in_poland(latitude: float | None, longitude: float | None) -> bool:
    if latitude is None or longitude is None:
        return False
    inside = False
    previous_lon, previous_lat = _POLAND_BORDER[-1]
    for current_lon, current_lat in _POLAND_BORDER:
        crosses_latitude = (current_lat > latitude) != (previous_lat > latitude)
        if crosses_latitude:
            crossing_lon = (previous_lon - current_lon) * (latitude - current_lat) / (
                previous_lat - current_lat
            ) + current_lon
            if longitude < crossing_lon:
                inside = not inside
        previous_lon, previous_lat = current_lon, current_lat
    return inside


def normalize_location(
    city: str,
    country: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict:
    clean_city = city.strip()
    clean_country = (country or "").strip()
    country_key = clean_country.casefold()
    if country_key in {"poland", "polska", "pl"}:
        is_poland = True
        clean_country = "Poland"
    elif clean_country:
        is_poland = False
    else:
        is_poland = _city_key(clean_city) in _POLISH_CITIES or _coordinates_in_poland(
            latitude, longitude
        )
        clean_country = "Poland" if is_poland else "unknown"
    return {
        "city": clean_city or "unknown",
        "country": clean_country or "unknown",
        "is_poland": int(is_poland),
    }
