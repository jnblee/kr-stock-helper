"""End-to-end tests that drive the CLI the way a user would."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kr_stock_helper import __version__
from kr_stock_helper.cli import main

PRICES = """date,close
2024-01-02,10000
2024-02-02,12000
2024-03-04,9000
2024-04-02,15000
"""

HOLDINGS = """symbol,quantity,price
AAA,80,1000
BBB,20,1000
"""

TARGETS = """symbol,weight
AAA,50
BBB,50
"""


@pytest.fixture()
def files(tmp_path: Path) -> dict[str, Path]:
    prices = tmp_path / "prices.csv"
    prices.write_text(PRICES, encoding="utf-8")
    holdings = tmp_path / "holdings.csv"
    holdings.write_text(HOLDINGS, encoding="utf-8")
    targets = tmp_path / "targets.csv"
    targets.write_text(TARGETS, encoding="utf-8")
    return {"prices": prices, "holdings": holdings, "targets": targets}


def test_returns_prints_a_report(
    files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["returns", str(files["prices"])]) == 0
    output = capsys.readouterr().out
    assert "Total return" in output
    assert "+50.00%" in output
    assert "2024-01-02 -> 2024-04-02" in output


def test_returns_json_is_machine_readable(
    files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["returns", str(files["prices"]), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_return_pct"] == pytest.approx(50.0)
    assert payload["max_drawdown_pct"] == pytest.approx(-25.0)


def test_dca_prints_the_simulation(
    files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["dca", str(files["prices"]), "--amount", "100000", "--day", "1"]) == 0
    output = capsys.readouterr().out
    assert "Monthly purchase of 100,000 won" in output
    assert "Shares bought" in output
    assert "Money-weighted IRR" in output


def test_dca_json_includes_contributions(
    files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["dca", str(files["prices"]), "--amount", "100000", "--day", "1", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["contributions"]) == 4
    assert payload["invested"] == "400000"


def test_rebalance_prints_a_table(
    files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "rebalance",
                "--holdings",
                str(files["holdings"]),
                "--targets",
                str(files["targets"]),
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "SELL" in output
    assert "BUY" in output
    assert "Portfolio value" in output


def test_rebalance_show_all_includes_hold_rows(
    files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "rebalance",
                "--holdings",
                str(files["holdings"]),
                "--targets",
                str(files["targets"]),
                "--show-all",
            ]
        )
        == 0
    )
    assert "Symbol" in capsys.readouterr().out


def test_missing_file_exits_with_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["returns", str(tmp_path / "missing.csv")]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "file not found" in captured.err


def test_version_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out
