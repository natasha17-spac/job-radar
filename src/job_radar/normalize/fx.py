import datetime

import httpx
from sqlalchemy import insert, select

from job_radar.schema import fx_rates

NBP_URL = "https://api.nbp.pl/api/exchangerates/rates/a"


def rate_to_pln(connection, currency: str, rate_date: datetime.date) -> float:
    code = currency.upper()
    if code == "PLN":
        return 1.0

    cached = connection.execute(
        select(fx_rates.c.rate_pln)
        .where(fx_rates.c.currency == code, fx_rates.c.date <= rate_date)
        .order_by(fx_rates.c.date.desc())
        .limit(1)
    ).scalar_one_or_none()
    if cached is not None:
        return float(cached)

    for days_back in range(8):
        requested_date = rate_date - datetime.timedelta(days=days_back)
        response = httpx.get(
            f"{NBP_URL}/{code.lower()}/{requested_date.isoformat()}/?format=json",
            timeout=15,
        )
        if response.status_code == 404:
            continue
        response.raise_for_status()
        payload = response.json()
        try:
            rate = float(payload["rates"][0]["mid"])
            effective_date = datetime.date.fromisoformat(
                payload["rates"][0]["effectiveDate"]
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"Invalid NBP exchange-rate response for {code}"
            ) from exc
        connection.execute(
            insert(fx_rates).values(date=effective_date, currency=code, rate_pln=rate)
        )
        return rate

    raise RuntimeError(f"NBP has no exchange rate for {code} on or before {rate_date}")
