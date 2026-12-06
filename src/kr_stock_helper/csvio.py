"""Readers for the small, hand-editable CSV files the CLI works with.

Three shapes are understood:

===============  ==========================  ==========================================
file             header                      meaning
===============  ==========================  ==========================================
price series     ``date,close``              one closing price per row, any interval
holdings         ``symbol,quantity,price``   what you own right now and its price
target weights   ``symbol,weight``           the mix you want to hold
===============  ==========================  ==========================================

Header names are matched case-insensitively and surrounding whitespace is
ignored, so ``Date, Close`` reads the same as ``date,close``.  Amounts may be
written with thousands separators (``1,200,000``) and dates as ``YYYY-MM-DD``,
``YYYY/MM/DD`` or ``YYYY.MM.DD``.

Every problem is reported as :class:`CsvFormatError` carrying the file name and,
where the file could be parsed far enough, the line number.
"""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

__all__ = [
    "CsvFormatError",
    "Holding",
    "PricePoint",
    "read_holdings",
    "read_prices",
    "read_targets",
]

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d")
_STRIPPED_CHARS = (" ", ",", "\u20a9", "\uffe6", "krw", "KRW")


class CsvFormatError(ValueError):
    """An input file is missing, empty, or not shaped like the expected table."""


@dataclass(frozen=True, slots=True)
class PricePoint:
    """A single closing price observation."""

    day: date
    close: Decimal


@dataclass(frozen=True, slots=True)
class Holding:
    """A position in a portfolio: ``quantity`` shares last priced at ``price``."""

    symbol: str
    quantity: int
    price: Decimal

    @property
    def value(self) -> Decimal:
        """Market value of the position in won."""
        return self.price * self.quantity


def _parse_date(raw: str, *, line: int) -> date:
    text = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise CsvFormatError(f"line {line}: cannot read date {raw!r} (expected YYYY-MM-DD)")


def _parse_decimal(raw: str, *, line: int, field: str) -> Decimal:
    text = raw.strip()
    for token in _STRIPPED_CHARS:
        text = text.replace(token, "")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise CsvFormatError(f"line {line}: {field} {raw!r} is not a number") from None
    if not value.is_finite():
        raise CsvFormatError(f"line {line}: {field} {raw!r} is not a finite number")
    return value


def _iter_rows(path: str | Path, required: tuple[str, ...]) -> Iterator[tuple[int, dict[str, str]]]:
    """Yield ``(line_number, {column: raw_text})`` for each data row of *path*."""
    file = Path(path)
    try:
        handle = file.open(newline="", encoding="utf-8-sig")
    except FileNotFoundError:
        raise CsvFormatError(f"{file}: file not found") from None
    except OSError as exc:  # pragma: no cover - depends on the filesystem
        raise CsvFormatError(f"{file}: cannot open ({exc.strerror})") from None

    with handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise CsvFormatError(f"{file}: file is empty; expected header {','.join(required)}")

        header = {name.strip().lower(): name for name in reader.fieldnames if name and name.strip()}
        missing = [column for column in required if column not in header]
        if missing:
            raise CsvFormatError(
                f"{file}: missing column(s) {', '.join(missing)}; "
                f"expected header {','.join(required)}"
            )

        for row in reader:
            values = {column: (row.get(header[column]) or "") for column in required}
            if not any(value.strip() for value in values.values()):
                continue
            yield reader.line_num, values


def read_prices(path: str | Path) -> list[PricePoint]:
    """Read a ``date,close`` file into ascending, duplicate-free price points.

    Raises :class:`CsvFormatError` for unreadable dates or amounts, non-positive
    prices, and repeated dates (a repeated date is almost always a mistake, and
    silently keeping one of the rows would distort every result downstream).
    """
    seen: dict[date, int] = {}
    points: list[PricePoint] = []

    for line, row in _iter_rows(path, ("date", "close")):
        day = _parse_date(row["date"], line=line)
        close = _parse_decimal(row["close"], line=line, field="close")
        if close <= 0:
            raise CsvFormatError(
                f"line {line}: close must be greater than zero, got {row['close']!r}"
            )
        if day in seen:
            raise CsvFormatError(
                f"line {line}: duplicate date {day.isoformat()} (already on line {seen[day]})"
            )
        seen[day] = line
        points.append(PricePoint(day, close))

    if not points:
        raise CsvFormatError(f"{path}: no price rows found")

    points.sort(key=lambda point: point.day)
    return points


def read_holdings(path: str | Path) -> list[Holding]:
    """Read a ``symbol,quantity,price`` file into holdings, in file order."""
    holdings: list[Holding] = []
    seen: set[str] = set()

    for line, row in _iter_rows(path, ("symbol", "quantity", "price")):
        symbol = row["symbol"].strip().upper()
        if not symbol:
            raise CsvFormatError(f"line {line}: symbol is empty")

        quantity_raw = _parse_decimal(row["quantity"], line=line, field="quantity")
        if quantity_raw != quantity_raw.to_integral_value():
            raise CsvFormatError(
                f"line {line}: quantity {row['quantity']!r} must be a whole number"
            )
        quantity = int(quantity_raw)
        if quantity < 0:
            raise CsvFormatError(f"line {line}: quantity must not be negative")

        price = _parse_decimal(row["price"], line=line, field="price")
        if price <= 0:
            raise CsvFormatError(
                f"line {line}: price must be greater than zero, got {row['price']!r}"
            )

        if symbol in seen:
            raise CsvFormatError(f"line {line}: symbol {symbol} appears more than once")
        seen.add(symbol)
        holdings.append(Holding(symbol=symbol, quantity=quantity, price=price))

    if not holdings:
        raise CsvFormatError(f"{path}: no holdings found")
    return holdings


def read_targets(path: str | Path) -> dict[str, Decimal]:
    """Read a ``symbol,weight`` file into weights that sum to exactly one.

    Weights may be written as fractions (``0.4``) or as percentages (``40``);
    the two are told apart by their total, which has to be close to 1 or to 100
    respectively.  The returned weights are normalised, so a file adding up to
    99.5% is accepted and scaled up to 1.0.
    """
    raw: dict[str, Decimal] = {}

    for line, row in _iter_rows(path, ("symbol", "weight")):
        symbol = row["symbol"].strip().upper()
        if not symbol:
            raise CsvFormatError(f"line {line}: symbol is empty")
        if symbol in raw:
            raise CsvFormatError(f"line {line}: symbol {symbol} appears more than once")

        weight = _parse_decimal(row["weight"], line=line, field="weight")
        if weight < 0:
            raise CsvFormatError(f"line {line}: weight must not be negative")
        raw[symbol] = weight

    if not raw:
        raise CsvFormatError(f"{path}: no target weights found")

    total = sum(raw.values(), start=Decimal(0))
    if Decimal("0.9") <= total <= Decimal("1.1"):
        scale = Decimal(1)
    elif Decimal("90") <= total <= Decimal("110"):
        scale = Decimal(100)
    else:
        raise CsvFormatError(
            f"{path}: weights add up to {total}, but they should add up to 1 (fractions) "
            "or 100 (percentages)"
        )

    return {symbol: weight / scale / (total / scale) for symbol, weight in raw.items()}
