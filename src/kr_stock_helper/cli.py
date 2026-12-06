"""Command line entry point for ``krstock``.

Three subcommands cover the day-to-day questions of a Korean equity account::

    krstock returns   prices.csv
    krstock dca       prices.csv --amount 500000 --day 5
    krstock rebalance --holdings holdings.csv --targets targets.csv --cash 500000

Every command prints a human-readable report; add ``--json`` for something a
script can consume.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path

from kr_stock_helper import __version__
from kr_stock_helper.csvio import CsvFormatError, read_holdings, read_prices, read_targets
from kr_stock_helper.dca import simulate_dca
from kr_stock_helper.metrics import TRADING_DAYS_PER_YEAR, summarize
from kr_stock_helper.rebalance import plan_rebalance

__all__ = ["main"]

PROGRAM = "krstock"


def _won(value: Decimal | int | float) -> str:
    """Format a won amount with thousands separators, dropping trailing zeros."""
    amount = Decimal(str(value)).quantize(Decimal("1"))
    return f"{amount:,.0f}"


def _price(value: Decimal) -> str:
    """Format a share price, keeping decimals only when the price has them."""
    if value == value.to_integral_value():
        return _won(value)
    return f"{value.normalize():,f}"


def _percent(value: float | None, *, signed: bool = True) -> str:
    if value is None:
        return "n/a"
    sign = "+" if signed and value > 0 else ""
    return f"{sign}{value * 100:.2f}%"


def _print_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    right: Sequence[int] = (),
) -> None:
    """Print a fixed-width table; columns in *right* are right-aligned."""
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def format_row(cells: Sequence[str]) -> str:
        padded = [
            cell.rjust(widths[index]) if index in right else cell.ljust(widths[index])
            for index, cell in enumerate(cells)
        ]
        return "  ".join(padded).rstrip()

    print(format_row(headers))
    print(format_row(["-" * width for width in widths]))
    for row in rows:
        print(format_row(row))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Offline helper for Korean equity portfolios: returns, DCA and rebalancing.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="command")

    returns = subparsers.add_parser("returns", help="summarise the performance of one price series")
    returns.add_argument("prices", type=Path, help="CSV with columns date,close")
    returns.add_argument(
        "--periods-per-year",
        type=int,
        default=TRADING_DAYS_PER_YEAR,
        help="observations per year used to annualise volatility (default: %(default)s)",
    )
    returns.add_argument("--json", action="store_true", help="print JSON instead of a report")

    dca = subparsers.add_parser("dca", help="simulate a monthly purchase plan")
    dca.add_argument("prices", type=Path, help="CSV with columns date,close")
    dca.add_argument("--amount", type=Decimal, required=True, help="won invested each month")
    dca.add_argument(
        "--day", type=int, default=5, help="day of the month to buy on (default: %(default)s)"
    )
    dca.add_argument(
        "--start", type=date.fromisoformat, default=None, help="first month (YYYY-MM-DD)"
    )
    dca.add_argument(
        "--end", type=date.fromisoformat, default=None, help="last month (YYYY-MM-DD)"
    )
    dca.add_argument("--json", action="store_true", help="print JSON instead of a report")

    rebalance = subparsers.add_parser("rebalance", help="turn a target mix into whole-share orders")
    rebalance.add_argument(
        "--holdings", type=Path, required=True, help="CSV with columns symbol,quantity,price"
    )
    rebalance.add_argument(
        "--targets", type=Path, required=True, help="CSV with columns symbol,weight"
    )
    rebalance.add_argument(
        "--cash", type=Decimal, default=Decimal(0), help="uninvested won in the account"
    )
    rebalance.add_argument("--json", action="store_true", help="print JSON instead of a report")
    rebalance.add_argument(
        "--show-all",
        action="store_true",
        help="include rows whose order is HOLD",
    )

    return parser


def _run_returns(args: argparse.Namespace) -> int:
    points = read_prices(args.prices)
    summary = summarize(points, periods_per_year=args.periods_per_year)

    if args.json:
        print(
            json.dumps(
                {
                    "file": str(args.prices),
                    "start": summary.start.isoformat(),
                    "end": summary.end.isoformat(),
                    "first_close": str(summary.first_close),
                    "last_close": str(summary.last_close),
                    "observations": summary.observations,
                    "total_return_pct": round(summary.total_return * 100, 4),
                    "cagr_pct": None if summary.cagr is None else round(summary.cagr * 100, 4),
                    "max_drawdown_pct": round(summary.max_drawdown.drawdown * 100, 4),
                    "max_drawdown_peak": summary.max_drawdown.peak.isoformat(),
                    "max_drawdown_trough": summary.max_drawdown.trough.isoformat(),
                    "volatility_pct": (
                        None if summary.volatility is None else round(summary.volatility * 100, 4)
                    ),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    days = (summary.end - summary.start).days
    print(f"Series            {args.prices}")
    print(
        f"Period            {summary.start} -> {summary.end} "
        f"({days} days, {summary.observations} prices)"
    )
    print(f"First / last      {_price(summary.first_close)} -> {_price(summary.last_close)}")
    print(f"Total return      {_percent(summary.total_return)}")
    print(f"CAGR              {_percent(summary.cagr)}")
    drawdown = summary.max_drawdown
    print(
        f"Max drawdown      {_percent(drawdown.drawdown)} "
        f"({drawdown.peak} -> {drawdown.trough})"
    )
    print(f"Volatility (ann.) {_percent(summary.volatility, signed=False)}")
    return 0


def _run_dca(args: argparse.Namespace) -> int:
    points = read_prices(args.prices)
    result = simulate_dca(
        points,
        amount=args.amount,
        day_of_month=args.day,
        start=args.start,
        end=args.end,
    )

    if args.json:
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        return 0

    print(f"Monthly purchase of {_won(args.amount)} won on day {args.day}")
    print(f"Prices             {args.prices}")
    print(
        f"Buys               {len(result.contributions)} "
        f"({result.contributions[0].day} -> {result.contributions[-1].day})"
    )
    print(f"Invested           {_won(result.invested)}")
    print(f"Shares bought      {result.shares:,}")
    print(f"Average cost       {_price(result.average_cost) if result.average_cost else 'n/a'}")
    print(f"Final price        {_price(result.final_price)} ({result.final_day})")
    print(f"Position value     {_won(result.final_value)}")
    print(f"Unspent cash       {_won(result.cash)}")
    print(f"Profit             {_won(result.profit)} ({_percent(result.return_pct)})")
    print(f"Money-weighted IRR {_percent(result.money_weighted_return)} p.a.")
    return 0


def _run_rebalance(args: argparse.Namespace) -> int:
    holdings = read_holdings(args.holdings)
    weights = read_targets(args.targets)
    plan = plan_rebalance(holdings, weights, cash=args.cash)

    if args.json:
        print(json.dumps(plan.as_dict(), ensure_ascii=False, indent=2))
        return 0

    rows = []
    for trade in plan.trades:
        if trade.shares == 0 and not args.show_all:
            continue
        rows.append(
            [
                trade.symbol,
                f"{trade.shares:,}",
                _price(trade.price),
                _won(trade.current_value),
                _won(trade.target_value),
                _won(trade.delta),
                trade.action,
                _won(trade.amount),
            ]
        )

    _print_table(
        ["Symbol", "Qty", "Price", "Current", "Target", "Delta", "Action", "Amount"],
        rows,
        right=(1, 2, 3, 4, 5, 7),
    )
    print()
    print(f"Portfolio value    {_won(plan.total_value)} (cash {_won(plan.cash)})")
    print(f"Raise / spend      {_won(plan.raised)} / {_won(plan.spent)}")
    print(f"Cash after trades  {_won(plan.cash_after)}")
    if not plan.needs_attention:
        print("The portfolio is already within one share of its targets.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse *argv* and run the requested command; returns a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    runners = {
        "returns": _run_returns,
        "dca": _run_dca,
        "rebalance": _run_rebalance,
    }
    try:
        return runners[args.command](args)
    except (CsvFormatError, ValueError) as exc:
        print(f"{PROGRAM}: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
