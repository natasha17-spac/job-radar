def salary_to_monthly(
    amount: float,
    period: str,
    currency: str,
    currency_rate: float,
) -> tuple[float, float]:
    period = period.lower()
    if currency.upper() == "PLN":
        pln = amount
    else:
        pln = amount * currency_rate
    if period == "hour":
        return pln * 168, pln
    if period == "day":
        return pln * 21, pln
    if period == "year":
        return pln / 12, pln / 12
    return pln, pln
