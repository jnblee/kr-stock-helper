"""Tests for the CSV readers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from kr_stock_helper.csvio import CsvFormatError, read_holdings, read_prices, read_targets


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_read_prices_sorts_by_date(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "prices.csv",
        "date,close\n2024-01-05,120\n2024-01-02,100\n2024-01-03,110\n",
    )
    points = read_prices(path)
    assert [point.day.isoformat() for point in points] == ["2024-01-02", "2024-01-03", "2024-01-05"]
    assert points[0].close == Decimal("100")


def test_header_case_and_spacing_are_forgiven(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", " Date , Close \n2024-01-02, 100 \n")
    assert read_prices(path)[0].close == Decimal("100")


def test_amounts_may_use_separators(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "date,close\n2024-01-02,\"1,234,500\"\n")
    assert read_prices(path)[0].close == Decimal("1234500")


def test_dates_may_use_slashes_and_dots(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "date,close\n2024/03/04,100\n2024.03.05,110\n")
    assert [point.day for point in read_prices(path)] == [date(2024, 3, 4), date(2024, 3, 5)]


def test_blank_lines_are_skipped(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "date,close\n\n2024-01-02,100\n,\n")
    assert len(read_prices(path)) == 1


def test_duplicate_dates_are_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "date,close\n2024-01-02,100\n2024-01-02,110\n")
    with pytest.raises(CsvFormatError, match="duplicate date"):
        read_prices(path)


def test_missing_column_names_the_expected_header(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "day,value\n2024-01-02,100\n")
    with pytest.raises(CsvFormatError, match="missing column"):
        read_prices(path)


def test_bad_date_reports_the_line(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "date,close\n2024-13-02,100\n")
    with pytest.raises(CsvFormatError, match="line 2"):
        read_prices(path)


def test_non_positive_price_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "date,close\n2024-01-02,0\n")
    with pytest.raises(CsvFormatError, match="greater than zero"):
        read_prices(path)


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(CsvFormatError, match="file not found"):
        read_prices(tmp_path / "nope.csv")


def test_empty_file_is_reported(tmp_path: Path) -> None:
    path = write(tmp_path, "prices.csv", "")
    with pytest.raises(CsvFormatError, match="empty"):
        read_prices(path)


def test_read_holdings(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "holdings.csv",
        "symbol,quantity,price\n005930,120,74800\n000660,3,168000\n",
    )
    holdings = read_holdings(path)
    assert [holding.symbol for holding in holdings] == ["005930", "000660"]
    assert holdings[0].value == Decimal("8976000")


def test_holdings_quantity_must_be_whole(tmp_path: Path) -> None:
    path = write(tmp_path, "holdings.csv", "symbol,quantity,price\nA,1.5,100\n")
    with pytest.raises(CsvFormatError, match="whole number"):
        read_holdings(path)


def test_holdings_reject_duplicate_symbols(tmp_path: Path) -> None:
    path = write(tmp_path, "holdings.csv", "symbol,quantity,price\nA,1,100\nA,2,100\n")
    with pytest.raises(CsvFormatError, match="more than once"):
        read_holdings(path)


def test_targets_accept_percentages(tmp_path: Path) -> None:
    path = write(tmp_path, "targets.csv", "symbol,weight\nA,60\nB,40\n")
    weights = read_targets(path)
    assert weights == {"A": Decimal("0.6"), "B": Decimal("0.4")}


def test_targets_accept_fractions_and_normalise(tmp_path: Path) -> None:
    path = write(tmp_path, "targets.csv", "symbol,weight\nA,0.5\nB,0.495\n")
    weights = read_targets(path)
    assert sum(weights.values()) == pytest.approx(1.0)
    assert weights["A"] > weights["B"]


def test_targets_reject_a_total_that_is_neither_percent_nor_fraction(tmp_path: Path) -> None:
    path = write(tmp_path, "targets.csv", "symbol,weight\nA,30\nB,20\n")
    with pytest.raises(CsvFormatError, match="add up to"):
        read_targets(path)


def test_targets_reject_negative_weights(tmp_path: Path) -> None:
    path = write(tmp_path, "targets.csv", "symbol,weight\nA,-10\nB,110\n")
    with pytest.raises(CsvFormatError, match="negative"):
        read_targets(path)
