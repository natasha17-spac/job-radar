def salary_to_monthly(
    amount: float,
    period: str,
    currency: str,
    currency_rate: float,
) -> tuple[float, float]:
    pln = amount if currency.upper() == "PLN" else amount * currency_rate
    unit = period.lower()
    if unit in {"hour", "hourly"}:
        return pln * 168, pln
    if unit in {"day", "daily"}:
        return pln * 21, pln / 8
    if unit in {"year", "yearly", "annual"}:
        monthly = pln / 12
        return monthly, monthly / 168
    if unit in {"week", "weekly"}:
        monthly = pln * 52 / 12
        return monthly, pln / 40
    return pln, pln / 168
