"""Static foreign exchange table and conversion to a base currency.

Rates are committed and offline so the pipeline never makes a network call. Each
value is the worth of one unit of the currency in USD. To convert into a base
currency that is not USD, the two rates are divided.
"""
from __future__ import annotations

# Worth of one unit of each currency in USD.
RATES = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "JPY": 0.0067,
}


def to_base(amount: float, currency: str, base_currency: str = "USD") -> float:
    """Convert an amount in ``currency`` into ``base_currency``."""
    if currency == base_currency:
        return float(amount)
    if currency not in RATES:
        raise KeyError(
            f"no FX rate for currency {currency!r}; add a reviewed rate to "
            "pipeline.fx.RATES or use a supported currency, then rerun"
        )
    if base_currency not in RATES:
        raise KeyError(
            f"no FX rate for base currency {base_currency!r}; add a reviewed rate to "
            "pipeline.fx.RATES or set SMP_BASE_CURRENCY to a supported currency, then rerun"
        )
    return float(amount) * (RATES[currency] / RATES[base_currency])
