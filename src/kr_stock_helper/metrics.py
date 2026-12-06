"""Performance statistics for a single price series.

The functions take the price points returned by :func:`kr_stock_helper.csvio.read_prices`
and make no assumption about the sampling interval beyond the annualisation
factor you pass in (252 observations per year by default, the usual count for
daily Korean market data; use 12 for monthly data).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from kr_stock_helper.csvio import PricePoint

__all__ = [
    "DAYS_PER_YEAR",
    "TRADING_DAYS_PER_YEAR",
    "Drawdown",
    "Summary",
    "annualized_volatility",
    "cagr",
    "daily_returns",
    "max_drawdown",
    "summarize",
    "total_return",
]

DAYS_PER_YEAR = 365.25
TRADING_DAYS_PER_YEAR = 252


@dataclass(frozen=True, slots=True)
class Drawdown:
    """The deepest peak-to-trough fall in a series, as a negative fraction."""

    drawdown: float
    peak: date
    trough: date


@dataclass(frozen=True, slots=True)
class Summary:
    """Everything the ``returns`` command reports, in one place."""

    start: date
    end: date
    first_close: Decimal
    last_close: Decimal
    observations: int
    total_return: float
    cagr: float | None
    max_drawdown: Drawdown
    volatility: float | None


def _check(points: Sequence[PricePoint], minimum: int, what: str) -> None:
    if len(points) < minimum:
        raise ValueError(f"{what} needs at least {minimum} price points, got {len(points)}")


def daily_returns(points: Sequence[PricePoint]) -> list[float]:
    """Simple period-over-period returns, one fewer than the number of points."""
    _check(points, 2, "a return series")
    returns: list[float] = []
    for previous, current in zip(points, points[1:], strict=False):
        if previous.close <= 0:
            raise ValueError(f"non-positive price on {previous.day.isoformat()}")
        returns.append(float(current.close / previous.close) - 1.0)
    return returns


def total_return(points: Sequence[PricePoint]) -> float:
    """Holding-period return from the first close to the last close."""
    _check(points, 2, "a total return")
    first, last = points[0].close, points[-1].close
    if first <= 0:
        raise ValueError("first price must be positive")
    return float(last / first) - 1.0


def cagr(points: Sequence[PricePoint]) -> float | None:
    """Compound annual growth rate, or ``None`` for a period shorter than a day."""
    _check(points, 2, "a CAGR")
    years = (points[-1].day - points[0].day).days / DAYS_PER_YEAR
    if years <= 0:
        return None
    growth = float(points[-1].close / points[0].close)
    if growth <= 0:
        return None
    return growth ** (1.0 / years) - 1.0


def max_drawdown(points: Sequence[PricePoint]) -> Drawdown:
    """The largest fall from a running high, with the dates that bracket it."""
    _check(points, 1, "a drawdown")
    peak_day = points[0].day
    peak_value = points[0].close
    worst = Drawdown(drawdown=0.0, peak=peak_day, trough=peak_day)

    for point in points[1:]:
        if point.close > peak_value:
            peak_value = point.close
            peak_day = point.day
            continue
        fall = float(point.close / peak_value) - 1.0
        if fall < worst.drawdown:
            worst = Drawdown(drawdown=fall, peak=peak_day, trough=point.day)

    return worst


def annualized_volatility(
    points: Sequence[PricePoint],
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> float | None:
    """Annualised sample standard deviation of period returns.

    Returns ``None`` when there are too few observations to estimate anything
    meaningful (fewer than three returns).
    """
    if periods_per_year <= 0:
        raise ValueError("periods_per_year must be positive")
    returns = daily_returns(points) if len(points) >= 2 else []
    if len(returns) < 3:
        return None
    return statistics.stdev(returns) * math.sqrt(periods_per_year)


def summarize(
    points: Sequence[PricePoint],
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> Summary:
    """Collect the usual performance figures into a :class:`Summary`."""
    _check(points, 2, "a summary")
    return Summary(
        start=points[0].day,
        end=points[-1].day,
        first_close=points[0].close,
        last_close=points[-1].close,
        observations=len(points),
        total_return=total_return(points),
        cagr=cagr(points),
        max_drawdown=max_drawdown(points),
        volatility=annualized_volatility(points, periods_per_year),
    )
