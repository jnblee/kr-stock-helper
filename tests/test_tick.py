"""Tests for tick sizes and tick rounding."""

from __future__ import annotations

from decimal import Decimal

import pytest

from kr_stock_helper.tick import max_affordable_shares, round_to_tick, tick_size


@pytest.mark.parametrize(
    ("price", "expected"),
    [
        ("1", "1"),
        ("1999", "1"),
        ("2000", "5"),
        ("4999", "5"),
        ("5000", "10"),
        ("19999", "10"),
        ("20000", "50"),
        ("49999", "50"),
        ("50000", "100"),
        ("199999", "100"),
        ("200000", "500"),
        ("499999", "500"),
        ("500000", "1000"),
        ("1200000", "1000"),
    ],
)
def test_tick_size_follows_the_krx_table(price: str, expected: str) -> None:
    assert tick_size(Decimal(price)) == Decimal(expected)


@pytest.mark.parametrize("price", ["0", "-1"])
def test_tick_size_rejects_non_positive_prices(price: str) -> None:
    with pytest.raises(ValueError, match="positive"):
        tick_size(Decimal(price))


@pytest.mark.parametrize(
    ("price", "direction", "expected"),
    [
        ("74812", "nearest", "74800"),
        ("74850", "nearest", "74900"),  # half up
        ("74812", "down", "74800"),
        ("74812", "up", "74900"),
        ("1999.5", "up", "2000"),
        ("4998", "up", "5000"),
        ("49999", "up", "50000"),
        ("50050", "nearest", "50100"),
        ("50020", "down", "50000"),
        ("1234", "nearest", "1234"),
    ],
)
def test_round_to_tick(price: str, direction: str, expected: str) -> None:
    assert round_to_tick(Decimal(price), direction) == Decimal(expected)


def test_rounded_prices_are_legal_quotes() -> None:
    for price in range(900, 600_000, 137):
        rounded = round_to_tick(Decimal(price))
        assert rounded > 0
        assert rounded % tick_size(rounded) == 0


def test_unknown_direction_is_rejected() -> None:
    with pytest.raises(ValueError, match="direction"):
        round_to_tick(Decimal("1000"), "sideways")


@pytest.mark.parametrize(
    ("budget", "price", "shares"),
    [
        ("1000000", "74800", 13),
        ("1000000", "1000000", 1),
        ("999", "1000", 0),
        ("0", "1000", 0),
    ],
)
def test_max_affordable_shares(budget: str, price: str, shares: int) -> None:
    assert max_affordable_shares(Decimal(budget), Decimal(price)) == shares


def test_max_affordable_shares_rejects_zero_price() -> None:
    with pytest.raises(ValueError, match="positive"):
        max_affordable_shares(Decimal("1000"), Decimal("0"))
