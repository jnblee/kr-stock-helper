"""Tests for the monthly DCA simulator."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from kr_stock_helper.csvio import PricePoint
from kr_stock_helper.dca import simulate_dca


def monthly(*prices: str) -> list[PricePoint]:
    """One price point on the first trading day of each month of 2024."""
    points = []
    for index, price in enumerate(prices, start=1):
        points.append(PricePoint(date(2024, index, 2), Decimal(price)))
    return points


def test_buys_whole_shares_and_carries_the_change() -> None:
    result = simulate_dca(monthly("10000", "20000", "25000"), amount=100_000, day_of_month=1)

    assert [item.shares for item in result.contributions] == [10, 5, 4]
    assert result.shares == 19
    assert result.invested == Decimal("300000")
    assert result.cash == Decimal("0")
    assert result.final_value == Decimal("475000")
    assert result.profit == Decimal("175000")
    assert result.return_pct == pytest.approx(175_000 / 300_000)


def test_spare_cash_accumulates_between_months() -> None:
    result = simulate_dca(monthly("30000", "30000", "30000"), amount=100_000, day_of_month=1)

    # 100,000 / 30,000 leaves 10,000; two months later that buys a fourth share.
    assert [item.shares for item in result.contributions] == [3, 3, 4]
    assert result.cash == Decimal("0")
    assert result.shares == 10


def test_contributions_happen_on_the_first_point_on_or_after_the_day() -> None:
    points = [
        PricePoint(date(2024, 3, 2), Decimal("1000")),
        PricePoint(date(2024, 3, 6), Decimal("1200")),
        PricePoint(date(2024, 3, 8), Decimal("1300")),
    ]
    result = simulate_dca(points, amount=10_000, day_of_month=5)

    assert [item.day for item in result.contributions] == [date(2024, 3, 6)]
    assert result.contributions[0].price == Decimal("1200")


def test_start_and_end_narrow_the_window() -> None:
    result = simulate_dca(
        monthly("10000", "10000", "10000", "10000"),
        amount=100_000,
        day_of_month=1,
        start=date(2024, 2, 1),
        end=date(2024, 3, 31),
    )

    assert len(result.contributions) == 2
    assert result.invested == Decimal("200000")


def test_money_weighted_return_is_positive_when_prices_rise() -> None:
    points = monthly("10000", "11000", "12000", "13000")
    points.append(PricePoint(date(2024, 4, 30), Decimal("13500")))
    result = simulate_dca(points, amount=100_000, day_of_month=1)
    assert result.money_weighted_return is not None
    assert result.money_weighted_return > 0


def test_money_weighted_return_is_negative_when_prices_fall() -> None:
    points = monthly("13000", "12000", "11000", "10000")
    points.append(PricePoint(date(2024, 4, 30), Decimal("9500")))
    result = simulate_dca(points, amount=100_000, day_of_month=1)
    assert result.money_weighted_return is not None
    assert result.money_weighted_return < 0


def test_money_weighted_return_needs_a_valuation_after_the_last_buy() -> None:
    points = [
        PricePoint(date(2024, 1, 2), Decimal("10000")),
        PricePoint(date(2024, 1, 30), Decimal("12000")),
    ]
    result = simulate_dca(points, amount=100_000, day_of_month=1, end=date(2024, 1, 2))
    assert len(result.contributions) == 1
    assert result.money_weighted_return is None


def test_result_is_json_friendly() -> None:
    payload = simulate_dca(monthly("10000", "20000"), amount=100_000, day_of_month=1).as_dict()
    assert payload["shares"] == 15
    assert payload["contributions"][0]["date"] == "2024-01-02"
    assert isinstance(payload["return_pct"], float)


@pytest.mark.parametrize(
    ("amount", "day", "message"),
    [
        (0, 5, "amount"),
        (-1000, 5, "amount"),
        (1000, 0, "day_of_month"),
        (1000, 32, "day_of_month"),
    ],
)
def test_invalid_arguments(amount: int, day: int, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        simulate_dca(monthly("10000", "10000"), amount=amount, day_of_month=day)


def test_needs_two_price_points() -> None:
    with pytest.raises(ValueError, match="at least two"):
        simulate_dca([PricePoint(date(2024, 1, 2), Decimal("100"))], amount=1000)


def test_start_after_end_is_rejected() -> None:
    with pytest.raises(ValueError, match="start"):
        simulate_dca(
            monthly("10000", "10000"),
            amount=1000,
            start=date(2024, 2, 1),
            end=date(2024, 1, 1),
        )


def test_window_without_a_purchase_day_is_rejected() -> None:
    points = [
        PricePoint(date(2024, 1, 2), Decimal("100")),
        PricePoint(date(2024, 1, 3), Decimal("100")),
    ]
    with pytest.raises(ValueError, match="no purchase date"):
        simulate_dca(points, amount=1000, day_of_month=25)
