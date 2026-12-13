def normalize_location(city: str, country: str = "Poland") -> dict:
    clean_city = city.strip()
    clean_country = country.strip() or "unknown"
    poland_names = {"poland", "polska", "pl"}
    return {
        "city": clean_city or "unknown",
        "country": clean_country,
        "is_poland": int(clean_country.lower() in poland_names),
    }
