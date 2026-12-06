"""Turn a current portfolio and a target mix into a concrete order list.

The plan compares each position's market value with its target value, then
trims overweights and tops up underweights in whole shares, using the cash
freed by sales (plus any cash you already hold).  Share counts are rounded down
so a plan never asks for more money than the account has; the untouched
remainder is reported as ``cash_after``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from kr_stock_helper.csvio import Holding

__all__ = ["RebalancePlan", "Trade", "plan_rebalance"]

_WON = Decimal("1")


@dataclass(frozen=True, slots=True)
class Trade:
    """A single line of the plan."""

    symbol: str
    action: str
    shares: int
    price: Decimal
    amount: Decimal
    current_value: Decimal
    target_value: Decimal

    @property
    def delta(self) -> Decimal:
        """Target minus current value; negative means overweight."""
        return self.target_value - self.current_value

    def as_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "action": self.action,
            "shares": self.shares,
            "price": str(self.price),
            "amount": str(self.amount),
            "current_value": str(self.current_value),
            "target_value": str(self.target_value),
            "delta": str(self.delta),
        }


@dataclass(frozen=True, slots=True)
class RebalancePlan:
    """A whole rebalance: the trades, the money raised and spent, the remainder."""

    total_value: Decimal
    cash: Decimal
    trades: tuple[Trade, ...]
    raised: Decimal
    spent: Decimal
    cash_after: Decimal

    @property
    def needs_attention(self) -> tuple[Trade, ...]:
        """Trades that actually move shares."""
        return tuple(trade for trade in self.trades if trade.shares > 0)

    def as_dict(self) -> dict[str, object]:
        return {
            "total_value": str(self.total_value),
            "cash": str(self.cash),
            "trades": [trade.as_dict() for trade in self.trades],
            "raised": str(self.raised),
            "spent": str(self.spent),
            "cash_after": str(self.cash_after),
        }


def _as_money(value: Decimal) -> Decimal:
    return value.quantize(_WON, ROUND_HALF_UP)


def plan_rebalance(
    holdings: Iterable[Holding],
    weights: Mapping[str, Decimal],
    cash: Decimal | int | float | str = Decimal(0),
) -> RebalancePlan:
    """Build a whole-share rebalancing plan.

    Args:
        holdings: current positions.  A position whose symbol is absent from
            *weights* is treated as a zero-weight holding and sold off.
        weights: target weights that sum to one, as returned by
            :func:`kr_stock_helper.csvio.read_targets`.
        cash: uninvested won in the account, counted in the portfolio total and
            available for purchases.

    Returns:
        A :class:`RebalancePlan`.  Sales are listed before purchases.

    Raises:
        ValueError: if the cash amount is negative, a weight is out of range, the
            weights do not sum to one, or a target symbol has no position (and
            so no price to plan with).
    """
    positions = list(holdings)
    available_cash = Decimal(str(cash))
    if available_cash < 0:
        raise ValueError("cash must not be negative")

    weight_total = sum(weights.values(), start=Decimal(0))
    if abs(weight_total - Decimal(1)) > Decimal("0.001"):
        raise ValueError(f"target weights must sum to 1, got {weight_total}")
    for symbol, weight in weights.items():
        if not Decimal(0) <= weight <= Decimal(1):
            raise ValueError(f"weight for {symbol} must be between 0 and 1, got {weight}")

    priced = {holding.symbol: holding for holding in positions}
    missing = sorted(set(weights) - set(priced))
    if missing:
        raise ValueError(
            "target symbols with no position (add them with quantity 0 and a price): "
            + ", ".join(missing)
        )

    total_value = sum((holding.value for holding in positions), start=Decimal(0)) + available_cash
    if total_value <= 0:
        raise ValueError("portfolio value must be greater than zero")

    orders: list[tuple[Holding, Decimal, Decimal, Decimal]] = []  # holding, target, delta
    for holding in positions:
        weight = weights.get(holding.symbol, Decimal(0))
        target_value = total_value * weight
        orders.append((holding, target_value, target_value - holding.value))

    trades: list[Trade] = []
    raised = Decimal(0)
    spent = Decimal(0)

    for holding, target_value, delta in orders:
        if delta >= 0:
            continue
        shares = min(holding.quantity, int(abs(delta) / holding.price))
        amount = _as_money(holding.price * shares)
        raised += amount
        trades.append(
            Trade(
                symbol=holding.symbol,
                action="SELL" if shares else "HOLD",
                shares=shares,
                price=holding.price,
                amount=amount,
                current_value=_as_money(holding.value),
                target_value=_as_money(target_value),
            )
        )

    budget = available_cash + raised
    buys: list[Trade] = []
    for holding, target_value, delta in sorted(
        (order for order in orders if order[2] > 0),
        key=lambda order: order[2],
        reverse=True,
    ):
        shares = int(delta / holding.price)
        affordable = int(budget / holding.price) if budget > 0 else 0
        shares = min(shares, affordable)
        amount = _as_money(holding.price * shares)
        budget -= amount
        spent += amount
        buys.append(
            Trade(
                symbol=holding.symbol,
                action="BUY" if shares else "HOLD",
                shares=shares,
                price=holding.price,
                amount=amount,
                current_value=_as_money(holding.value),
                target_value=_as_money(target_value),
            )
        )

    ordered_trades = tuple(trades) + tuple(buys)

    return RebalancePlan(
        total_value=_as_money(total_value),
        cash=_as_money(available_cash),
        trades=ordered_trades,
        raised=_as_money(raised),
        spent=_as_money(spent),
        cash_after=_as_money(available_cash + raised - spent),
    )
