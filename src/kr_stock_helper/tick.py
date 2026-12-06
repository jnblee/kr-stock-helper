"""Korean equity tick sizes (호가 단위) and the rounding rules built on them.

KRX quotes prices in steps that widen as the price rises.  Since January 2023
the unified table is::

    price (won)                 tick (won)
    under 2,000                 1
    2,000 - under 5,000         5
    5,000 - under 20,000        10
    20,000 - under 50,000       50
    50,000 - under 200,000      100
    200,000 - under 500,000     500
    500,000 and over            1,000

Rounding is done with the tick that applies at the input price, then re-checked
once in case the result crossed into a wider band (rounding 1,998 up gives
2,000, which is a legal multiple of the new band's 5 won tick, but the reverse
can happen with larger steps).
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

__all__ = ["ROUNDING_MODES", "max_affordable_shares", "round_to_tick", "tick_size"]

ROUNDING_MODES = ("nearest", "up", "down")

_TIERS: tuple[tuple[Decimal, Decimal], ...] = (
    (Decimal("2000"), Decimal("1")),
    (Decimal("5000"), Decimal("5")),
    (Decimal("20000"), Decimal("10")),
    (Decimal("50000"), Decimal("50")),
    (Decimal("200000"), Decimal("100")),
    (Decimal("500000"), Decimal("500")),
)

_ROUNDING = {
    "nearest": ROUND_HALF_UP,
    "up": ROUND_CEILING,
    "down": ROUND_FLOOR,
}


def tick_size(price: Decimal | int | float | str) -> Decimal:
    """Return the tick size in won for a share price."""
    value = Decimal(str(price))
    if not value.is_finite() or value <= 0:
        raise ValueError(f"price must be a positive number, got {price!r}")
    for upper_bound, step in _TIERS:
        if value < upper_bound:
            return step
    return Decimal("1000")


def round_to_tick(price: Decimal | int | float | str, direction: str = "nearest") -> Decimal:
    """Round *price* to a legal quote.

    ``direction`` is ``"nearest"``, ``"up"`` (never cheaper) or ``"down"``
    (never dearer).  The result is always a multiple of the tick of the band it
    lands in.
    """
    if direction not in _ROUNDING:
        raise ValueError(f"direction must be one of {', '.join(ROUNDING_MODES)}")

    value = Decimal(str(price))
    if not value.is_finite() or value <= 0:
        raise ValueError(f"price must be a positive number, got {price!r}")

    step = tick_size(value)
    for _ in range(3):
        rounded = (value / step).to_integral_value(rounding=_ROUNDING[direction]) * step
        if rounded <= 0:
            rounded = step
        new_step = tick_size(rounded)
        if new_step == step:
            return rounded
        step = new_step
    return rounded


def max_affordable_shares(budget: Decimal, price: Decimal) -> int:
    """Whole shares of *price* that fit in *budget* (Korean accounts trade whole shares)."""
    if price <= 0:
        raise ValueError("price must be positive")
    if budget <= 0:
        return 0
    return int(budget / price)
