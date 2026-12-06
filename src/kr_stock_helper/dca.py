"""Monthly dollar-cost averaging (적립식 매수) simulation in whole shares.

The simulator buys as many whole shares as the accumulated cash allows on one
trading day per month, carries the spare change into the next month, and
reports both the simple return on money invested and a money-weighted annual
return (IRR) that accounts for the timing of each contribution.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from kr_stock_helper.csvio import PricePoint
from kr_stock_helper.metrics import DAYS_PER_YEAR
from kr_stock_helper.tick import max_affordable_shares

__all__ = ["Contribution", "DcaResult", "simulate_dca"]

_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Contribution:
    """One monthly purchase: what went in, at what price, and what it bought."""

    day: date
    amount: Decimal
    price: Decimal
    shares: int
    spent: Decimal


@dataclass(frozen=True, slots=True)
class DcaResult:
    """Outcome of a DCA simulation."""

    contributions: tuple[Contribution, ...]
    invested: Decimal
    shares: int
    average_cost: Decimal | None
    final_day: date
    final_price: Decimal
    final_value: Decimal
    cash: Decimal
    profit: Decimal
    return_pct: float
    money_weighted_return: float | None

    def as_dict(self) -> dict[str, object]:
        """A JSON-friendly view of the result."""
        return {
            "contributions": [
                {
                    "date": item.day.isoformat(),
                    "amount": str(item.amount),
                    "price": str(item.price),
                    "shares": item.shares,
                    "spent": str(item.spent),
                }
                for item in self.contributions
            ],
            "invested": str(self.invested),
            "shares": self.shares,
            "average_cost": None if self.average_cost is None else str(self.average_cost),
            "final_date": self.final_day.isoformat(),
            "final_price": str(self.final_price),
            "final_value": str(self.final_value),
            "cash": str(self.cash),
            "profit": str(self.profit),
            "return_pct": round(self.return_pct * 100, 4),
            "money_weighted_return_pct": (
                None if self.money_weighted_return is None
                else round(self.money_weighted_return * 100, 4)
            ),
        }


def _monthly_purchase_days(points: Sequence[PricePoint], day_of_month: int) -> list[PricePoint]:
    """The first observation of each month on or after ``day_of_month``."""
    by_month: dict[tuple[int, int], list[PricePoint]] = {}
    for point in points:
        by_month.setdefault((point.day.year, point.day.month), []).append(point)

    schedule: list[PricePoint] = []
    for key in sorted(by_month):
        month_points = sorted(by_month[key], key=lambda item: item.day)
        for point in month_points:
            if point.day.day >= day_of_month:
                schedule.append(point)
                break
    return schedule


def _money_weighted_return(flows: Sequence[tuple[date, Decimal]]) -> float | None:
    """Annual IRR of dated cash flows, or ``None`` when it is not defined."""
    if len(flows) < 2 or not any(amount > 0 for _, amount in flows):
        return None
    if not any(amount < 0 for _, amount in flows):
        return None

    start = flows[0][0]

    def npv(rate: float) -> float:
        total = 0.0
        for day, amount in flows:
            years = (day - start).days / DAYS_PER_YEAR
            total += float(amount) / (1.0 + rate) ** years
        return total

    low, high = -0.9999, 10.0
    npv_low, npv_high = npv(low), npv(high)
    if npv_low * npv_high > 0:
        return None

    for _ in range(200):
        middle = (low + high) / 2
        value = npv(middle)
        if abs(value) < 1e-9 or (high - low) < 1e-10:
            return middle
        if value * npv_low > 0:
            low, npv_low = middle, value
        else:
            high = middle
    return (low + high) / 2


def simulate_dca(
    points: Sequence[PricePoint],
    amount: Decimal | int | float | str,
    day_of_month: int = 5,
    start: date | None = None,
    end: date | None = None,
) -> DcaResult:
    """Buy ``amount`` won of shares on one day each month and report the result.

    Args:
        points: closing prices, in any order.
        amount: won contributed each month; must be positive.
        day_of_month: the day to buy on.  If the series has no observation on or
            after that day in a month, that month is skipped.
        start: first month to buy in (inclusive), defaults to the first point.
        end: last month to buy in (inclusive), defaults to the last point.

    Returns:
        A :class:`DcaResult` including the per-month contributions and the
        unspent cash left over from share-price rounding.

    Raises:
        ValueError: if the series is too short, the amount is not positive, the
            window contains no purchase date, or ``start`` is after ``end``.
    """
    contribution_amount = Decimal(str(amount))
    if contribution_amount <= 0:
        raise ValueError("amount must be greater than zero")
    if not 1 <= day_of_month <= 31:
        raise ValueError("day_of_month must be between 1 and 31")

    ordered = sorted(points, key=lambda point: point.day)
    if len(ordered) < 2:
        raise ValueError("a DCA simulation needs at least two price points")

    if start is not None and end is not None and start > end:
        raise ValueError("start must not be after end")

    window = [
        point
        for point in ordered
        if (start is None or point.day >= start) and (end is None or point.day <= end)
    ]
    if not window:
        raise ValueError("no price data in the requested window")

    schedule = _monthly_purchase_days(window, day_of_month)
    if not schedule:
        raise ValueError(
            f"no purchase date in the window; every month ends before day {day_of_month}"
        )

    final = window[-1]
    cash = Decimal(0)
    shares = 0
    contributions: list[Contribution] = []

    for point in schedule:
        cash += contribution_amount
        bought = max_affordable_shares(cash, point.close)
        spent = point.close * bought
        cash -= spent
        shares += bought
        contributions.append(
            Contribution(
                day=point.day,
                amount=contribution_amount,
                price=point.close,
                shares=bought,
                spent=spent,
            )
        )

    invested = contribution_amount * len(contributions)
    final_value = final.close * shares + cash
    # The value of the position alone, used for the simple return on investment.
    position_value = final.close * shares
    profit = final_value - invested
    average_cost = (invested / shares) if shares else None

    flows: list[tuple[date, Decimal]] = [
        (item.day, -item.amount) for item in contributions if item.amount > 0
    ]
    if final.day > contributions[-1].day:
        flows.append((final.day, final_value))

    return DcaResult(
        contributions=tuple(contributions),
        invested=invested,
        shares=shares,
        average_cost=None if average_cost is None else average_cost.quantize(_CENT, ROUND_HALF_UP),
        final_day=final.day,
        final_price=final.close,
        final_value=position_value.quantize(_CENT, ROUND_HALF_UP),
        cash=cash.quantize(_CENT, ROUND_HALF_UP),
        profit=profit.quantize(_CENT, ROUND_HALF_UP),
        return_pct=float(profit / invested) if invested else 0.0,
        money_weighted_return=_money_weighted_return(flows),
    )
