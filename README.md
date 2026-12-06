# kr-stock-helper

[![CI](https://github.com/jnblee/kr-stock-helper/actions/workflows/ci.yml/badge.svg)](https://github.com/jnblee/kr-stock-helper/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A small command line tool for the arithmetic that comes up every month in a Korean
equity account: how a price series performed, what a monthly purchase plan would have
returned, and which orders would bring a portfolio back to a target mix.

`krstock` has no dependencies outside the Python standard library, never touches a broker
or the network, and works on plain CSV files you export from anywhere — your broker's
history download, a spreadsheet, or a KRX data page. Everything is computed in won, in
whole shares, with the tick sizes Korean exchanges quote in.

```
$ krstock returns examples/prices_sample.csv
Series            examples/prices_sample.csv
Period            2024-01-08 -> 2024-12-30 (357 days, 52 prices)
First / last      71,200 -> 79,800
Total return      +12.08%
CAGR              +12.37%
Max drawdown      -17.96% (2024-04-22 -> 2024-07-08)
Volatility (ann.) 33.04%
```

## Why another portfolio script?

Korean accounts trade in **whole shares** and quote prices in **widening tick steps**
(1 won below ₩2,000, 5 won below ₩5,000, … 1,000 won above ₩500,000). A monthly purchase
plan therefore cannot buy 6.42 shares, and a rebalancing plan has to decide, on purpose,
where the leftover cash goes. Most spreadsheet templates ignore both facts and quietly
report a portfolio that could never exist. `krstock` keeps the rounding visible:

- every purchase is a whole number of shares, and the spare change is carried into the
  next month instead of disappearing;
- every rebalancing order is rounded **down**, so a plan never asks for more money than
  the account holds, and the untouched remainder is reported as `Cash after trades`;
- weights may be written as percentages (`40`) or fractions (`0.4`), and the file is
  normalised instead of silently misread.

## Install

```bash
pipx install kr-stock-helper            # or: pip install kr-stock-helper
```

From a checkout, for development:

```bash
git clone https://github.com/jnblee/kr-stock-helper.git
cd kr-stock-helper
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.10 or newer. No other runtime requirements.

## The three commands

### `returns` — performance of one price series

```bash
krstock returns examples/prices_sample.csv
```

```text
Series            examples/prices_sample.csv
Period            2024-01-08 -> 2024-12-30 (357 days, 52 prices)
First / last      71,200 -> 79,800
Total return      +12.08%
CAGR              +12.37%
Max drawdown      -17.96% (2024-04-22 -> 2024-07-08)
Volatility (ann.) 33.04%
```

`--periods-per-year 12` annualises volatility for monthly observations (the default is
252, the usual count for daily Korean market data). `--json` prints the same numbers for a
script.

### `dca` — monthly purchase simulation

Buy a fixed won amount on one day of each month, for as many months as the price file
covers:

```bash
krstock dca examples/prices_sample.csv --amount 300000 --day 5
```

```text
Monthly purchase of 300,000 won on day 5
Prices             examples/prices_sample.csv
Buys               12 (2024-01-08 -> 2024-12-09)
Invested           3,600,000
Shares bought      48
Average cost       75,000
Final price        79,800 (2024-12-30)
Position value     3,830,400
Unspent cash       30,800
Profit             261,200 (+7.26%)
Money-weighted IRR +14.28% p.a.
```

- If a month has no price on or after `--day`, that month is skipped rather than guessed.
- `Profit` includes the cash that share-price rounding left over, so it reconciles with
  `Position value` + `Unspent cash` − `Invested`.
- The money-weighted return (IRR) accounts for the fact that later contributions had less
  time to compound; the simple return does not. `--start` and `--end` restrict the window.

### `rebalance` — target mix to whole-share orders

```bash
krstock rebalance \
  --holdings examples/holdings_sample.csv \
  --targets  examples/targets_sample.csv \
  --cash 500000
```

```text
Symbol  Qty    Price    Current     Target      Delta  Action     Amount
------  ---  -------  ---------  ---------  ---------  ------  ---------
005930    6   74,800  8,976,000  8,502,800   -473,200  SELL      448,800
000660    3  168,000  5,880,000  5,314,250   -565,750  SELL      504,000
035420    2  205,000  3,690,000  3,188,550   -501,450  SELL      410,000
069500   50   36,850  2,211,000  4,251,400  2,040,400  BUY     1,842,500

Portfolio value    21,257,000 (cash 500,000)
Raise / spend      1,362,800 / 1,842,500
Cash after trades  20,300
```

Sales are listed first because they fund the purchases. `--show-all` also lists positions
that are already on target. A holding missing from the targets file is treated as a zero
weight and sold. A target for a symbol you do not hold yet needs a row with quantity `0`
and a current price — the tool does not look prices up.

## File formats

| file | header | notes |
| --- | --- | --- |
| price series | `date,close` | any interval; duplicate dates are rejected |
| holdings | `symbol,quantity,price` | whole shares; `price` is today's price |
| target weights | `symbol,weight` | percentages or fractions, either is accepted |

Amounts may use thousands separators (`1,234,500`), dates may be written `2024-12-30`,
`2024/12/30` or `2024.12.30`, and a UTF-8 BOM (what Excel writes) is fine. Blank lines are
skipped. Every error names the file and the line:

```text
$ krstock returns broken.csv
krstock: error: broken.csv: line 4: duplicate date 2024-03-05 (already on line 3)
```

## How the numbers are calculated

| figure | definition |
| --- | --- |
| total return | last close / first close − 1 |
| CAGR | (last / first)^(1 / years) − 1, `years` = calendar days / 365.25 |
| max drawdown | deepest close below a running high, as a negative fraction |
| volatility | sample standard deviation of period returns × √252 |
| average cost | total contributions / shares bought |
| money-weighted return | annual IRR of (−contribution at each buy date, +final value), solved by bisection |
| rebalancing orders | `floor(abs(target − current) / price)` shares, capped by available cash |

The tick table (since January 2023): 1 won below 2,000; 5 won below 5,000; 10 won below
20,000; 50 won below 50,000; 100 won below 200,000; 500 won below 500,000; 1,000 won above
that. `round_to_tick()` re-checks the band after rounding, so a result never lands on an
illegal quote.

## What it does not do

- No broker connection, no order placement — the output is a plan you place yourself.
- No fees, taxes or dividends: feed `close` values that already include what you want
  counted, or subtract fees from the amounts you pass in.
- Prices come from you. The sample files under `examples/` are synthetic demo data, not
  market history.

## Development

```bash
pytest            # 97 tests, no network, no fixtures to download
ruff check .
```

The package is plain standard-library Python: `csvio` (parsing), `metrics`, `tick`, `dca`,
`rebalance`, and `cli` for argument handling and printing. Library use is fine too:

```python
from decimal import Decimal
from kr_stock_helper import read_prices, simulate_dca

result = simulate_dca(read_prices("examples/prices_sample.csv"), Decimal(300_000), day_of_month=5)
print(result.shares, result.return_pct)
```

## License

MIT — see [LICENSE](LICENSE).

## 한국어 요약

한국 주식 계좌의 월말 점검을 위한 오프라인 CLI입니다. `returns`는 가격 시계열의 수익률·CAGR·
최대낙폭·변동성을, `dca`는 매월 적립식 매수(정수 주, 잔액 이월) 결과와 금액가중수익률(IRR)을,
`rebalance`는 목표 비중에 맞춘 주문 목록(매도 우선, 잔여 현금 표시)을 계산합니다. 호가 단위를
지키고, 외부 API 키나 네트워크 없이 CSV 파일만으로 동작합니다.
