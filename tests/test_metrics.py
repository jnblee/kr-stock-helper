"""Tests for the performance statistics."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from kr_stock_helper.csvio import PricePoint
from kr_stock_helper.metrics import (
    annualized_volatility,
    cagr,
    daily_returns,
    max_drawdown,
    summarize,
    total_return,
)


def series(*prices: str, start: date = date(2024, 1, 2)) -> list[PricePoint]:
    """Build a series of one price per day from string prices."""
    return [
        PricePoint(start + timedelta(days=index), Decimal(price))
        for index, price in enumerate(prices)
    ]


def test_total_return_uses_first_and_last_close() -> None:
    points = series("100", "120", "150")
    assert total_return(points) == pytest.approx(0.5)


def test_total_return_ignores_the_path_between() -> None:
    points = series("100", "40", "100")
    assert total_return(points) == pytest.approx(0.0)


def test_daily_returns_chain_to_the_total_return() -> None:
    points = series("100", "110", "99", "120")
    returns = daily_returns(points)
    compounded = 1.0
    for value in returns:
        compounded *= 1.0 + value
    assert len(returns) == 3
    assert compounded - 1.0 == pytest.approx(total_return(points))


def test_cagr_of_a_doubling_over_two_years() -> None:
    points = [
        PricePoint(date(2022, 1, 1), Decimal("100")),
        PricePoint(date(2024, 1, 1), Decimal("200")),
    ]
    assert cagr(points) == pytest.approx(0.4142, abs=1e-3)  # 2 ** 0.5 - 1


def test_cagr_is_none_when_the_period_is_too_short() -> None:
    points = [
        PricePoint(date(2024, 1, 1), Decimal("100")),
        PricePoint(date(2024, 1, 1), Decimal("120")),
    ]
    assert cagr(points) is None


def test_max_drawdown_finds_peak_and_trough() -> None:
    points = series("100", "120", "90", "95", "130", "117")
    result = max_drawdown(points)
    assert result.drawdown == pytest.approx(-0.25)
    assert result.peak == date(2024, 1, 3)
    assert result.trough == date(2024, 1, 4)


def test_max_drawdown_of_a_monotonic_rise_is_zero() -> None:
    result = max_drawdown(series("100", "110", "120"))
    assert result.drawdown == 0.0
    assert result.peak == result.trough == date(2024, 1, 2)


def test_volatility_of_constant_returns_is_zero() -> None:
    points = series("100", "110", "121", "133.1")
    assert annualized_volatility(points) == pytest.approx(0.0, abs=1e-12)


def test_volatility_scales_with_the_annualisation_factor() -> None:
    points = series("100", "110", "99", "105", "102")
    daily = annualized_volatility(points, periods_per_year=252)
    monthly = annualized_volatility(points, periods_per_year=12)
    assert daily is not None and monthly is not None
    assert daily / monthly == pytest.approx((252 / 12) ** 0.5)


def test_volatility_needs_enough_observations() -> None:
    assert annualized_volatility(series("100", "110")) is None


def test_summarize_collects_the_figures() -> None:
    summary = summarize(series("100", "120", "90", "150"))
    assert summary.observations == 4
    assert summary.first_close == Decimal("100")
    assert summary.last_close == Decimal("150")
    assert summary.total_return == pytest.approx(0.5)
    assert summary.max_drawdown.drawdown == pytest.approx(-0.25)


def test_series_too_short_raises() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        total_return(series("100"))
