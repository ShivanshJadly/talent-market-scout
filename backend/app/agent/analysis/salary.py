import math
import re
from statistics import median, quantiles

from ..state import CompensationStats, Posting

MARKET_CURRENCY = {
    "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL", "ca": "CAD",
    "ch": "CHF", "de": "EUR", "es": "EUR", "fr": "EUR", "gb": "GBP",
    "in": "INR", "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD",
    "pl": "PLN", "sg": "SGD", "us": "USD", "za": "ZAR",
}

PERIOD_FACTORS = {
    "annual": 1, "annually": 1, "annum": 1, "year": 1, "yearly": 1, "yr": 1,
    "month": 12, "monthly": 12, "mo": 12,
    "week": 52, "weekly": 52, "wk": 52,
    "day": 260, "daily": 260,
    "hour": 2080, "hourly": 2080, "hr": 2080,
}

PAY_QUOTE = re.compile(
    r"(?<![\w.,])(?P<amount>\d[\d,]*(?:\.\d+)?)\s*(?P<thousands>k)?"
    r"\s*(?:(?:/\s*|per\s+)(?P<period>"
    + "|".join(sorted(PERIOD_FACTORS, key=len, reverse=True))
    + r")|(?P<adverb>annually|yearly|monthly|weekly|daily|hourly))\b",
    re.IGNORECASE,
)


def annual_factor(posting: Posting, bounds: list[float]) -> int | None:
    period = posting["pay_period"]
    if period:
        return PERIOD_FACTORS.get(period.removeprefix("per ").lstrip("/"))

    # Use the snippet only when it pairs a structured pay amount with a period.
    factors: set[int] = set()
    for match in PAY_QUOTE.finditer(posting["description"]):
        amount = float(match["amount"].replace(",", ""))
        if match["thousands"]:
            amount *= 1000
        if amount in bounds:
            factors.add(PERIOD_FACTORS[(match["period"] or match["adverb"]).lower()])
    return next(iter(factors)) if len(factors) == 1 else None


def pay_bounds(posting: Posting) -> list[float]:
    return [
        bound for bound in (posting["salary_min"], posting["salary_max"])
        if bound is not None and math.isfinite(bound) and bound > 0
    ]


def disclosure_status_known(posting: Posting) -> bool:
    return posting["salary_predicted"] is not None or not pay_bounds(posting)


def compensation_stats(postings: list[Posting], country: str) -> CompensationStats:
    currency = MARKET_CURRENCY.get(country)
    disclosures = 0
    annual_pay: dict[str, float] = {}
    for posting in postings:
        bounds = pay_bounds(posting)
        if not bounds or posting["salary_predicted"] is not False:
            continue
        disclosures += 1
        if currency is None or posting["currency"] not in (None, currency):
            continue
        if len(bounds) == 2 and bounds[0] > bounds[1]:
            continue
        factor = annual_factor(posting, bounds)
        if factor is not None:
            value = (bounds[0] / 2 + bounds[-1] / 2) * factor
            if math.isfinite(value):
                annual_pay[posting["id"]] = value

    values = list(annual_pay.values())
    midpoint = median(values) if values else None
    p25, p75 = midpoint, midpoint
    if len(values) > 1:
        p25, _, p75 = quantiles(values, n=4, method="inclusive")
    return {
        "disclosed_pay_count": disclosures,
        "pay_disclosure_rate": disclosures / len(postings) if postings else 0.0,
        "salary_sample_count": len(values),
        "salary_currency": currency,
        "salary_period": "annual",
        "salary_median": midpoint,
        "salary_p25": p25,
        "salary_p75": p75,
        "annual_pay_by_posting": annual_pay,
    }
