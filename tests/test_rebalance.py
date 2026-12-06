"""Tests for the rebalancing planner."""

from __future__ import annotations

from decimal import Decimal

import pytest

from kr_stock_helper.csvio import Holding
from kr_stock_helper.rebalance import plan_rebalance


def holding(symbol: str, quantity: int, price: str) -> Holding:
    return Holding(symbol=symbol, quantity=quantity, price=Decimal(price))


def test_a_balanced_portfolio_needs_no_trades() -> None:
    plan = plan_rebalance(
        [holding("A", 50, "1000"), holding("B", 50, "1000")],
        {"A": Decimal("0.5"), "B": Decimal("0.5")},
    )
    assert plan.needs_attention == ()
    assert plan.total_value == Decimal("100000")
    assert plan.cash_after == Decimal("0")


def test_overweight_position_is_trimmed_to_fund_the_underweight() -> None:
    plan = plan_rebalance(
        [holding("A", 80, "1000"), holding("B", 20, "1000")],
        {"A": Decimal("0.5"), "B": Decimal("0.5")},
    )
    actions = {trade.symbol: (trade.action, trade.shares) for trade in plan.trades}
    assert actions == {"A": ("SELL", 30), "B": ("BUY", 30)}
    assert plan.raised == Decimal("30000")
    assert plan.spent == Decimal("30000")
    assert plan.cash_after == Decimal("0")


def test_sales_are_listed_before_purchases() -> None:
    plan = plan_rebalance(
        [holding("A", 80, "1000"), holding("B", 20, "1000")],
        {"A": Decimal("0.5"), "B": Decimal("0.5")},
    )
    assert [trade.action for trade in plan.trades] == ["SELL", "BUY"]


def test_purchases_are_limited_by_available_cash() -> None:
    # A's trim is rounded down to 16 shares (48,000 won) while B would want 49
    # shares (49,000 won), so the plan buys 48 and leaves no cash behind.
    plan = plan_rebalance(
        [holding("A", 33, "3000"), holding("B", 0, "1000")],
        {"A": Decimal("0.5"), "B": Decimal("0.5")},
    )
    trades = {trade.symbol: trade for trade in plan.trades}
    assert trades["A"].shares == 16
    assert trades["A"].amount == Decimal("48000")
    assert trades["B"].shares == 48
    assert plan.cash_after == Decimal("0")


def test_cash_is_part_of_the_portfolio_and_can_be_invested() -> None:
    plan = plan_rebalance(
        [holding("A", 100, "1000"), holding("B", 0, "1000")],
        {"A": Decimal("0.5"), "B": Decimal("0.5")},
        cash=Decimal("100000"),
    )
    trades = {trade.symbol: trade for trade in plan.trades}
    assert plan.total_value == Decimal("200000")
    assert trades["B"].action == "BUY"
    assert trades["B"].shares == 100
    assert plan.cash_after == Decimal("0")


def test_target_symbol_without_a_position_is_rejected() -> None:
    with pytest.raises(ValueError, match="no position"):
        plan_rebalance([holding("A", 10, "1000")], {"A": Decimal("0.5"), "B": Decimal("0.5")})


def test_position_missing_from_the_targets_is_liquidated() -> None:
    plan = plan_rebalance(
        [holding("A", 10, "1000"), holding("OLD", 5, "2000")],
        {"A": Decimal("1")},
    )
    trades = {trade.symbol: trade for trade in plan.trades}
    assert trades["OLD"].action == "SELL"
    assert trades["OLD"].shares == 5
    assert trades["A"].shares == 10


def test_weights_must_sum_to_one() -> None:
    with pytest.raises(ValueError, match="sum to 1"):
        plan_rebalance([holding("A", 10, "1000")], {"A": Decimal("0.6")})


def test_negative_cash_is_rejected() -> None:
    with pytest.raises(ValueError, match="negative"):
        plan_rebalance([holding("A", 10, "1000")], {"A": Decimal("1")}, cash=Decimal("-1"))


def test_portfolio_without_value_is_rejected() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        plan_rebalance([holding("A", 0, "1000")], {"A": Decimal("1")})


def test_plan_is_json_friendly() -> None:
    plan = plan_rebalance(
        [holding("A", 80, "1000"), holding("B", 20, "1000")],
        {"A": Decimal("0.5"), "B": Decimal("0.5")},
    )
    payload = plan.as_dict()
    assert payload["total_value"] == "100000"
    assert payload["trades"][0]["action"] == "SELL"
    assert isinstance(payload["trades"][0]["shares"], int)
