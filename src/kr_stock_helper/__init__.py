"""Offline portfolio math for Korean equity accounts.

``krstock`` has no dependencies outside the standard library and no network
calls: it works on the CSV files you give it.

>>> from kr_stock_helper import PricePoint, tick_size
>>> from decimal import Decimal
>>> from datetime import date
>>> tick_size(Decimal("74800"))
Decimal('100')
"""

from kr_stock_helper.csvio import (
    CsvFormatError,
    Holding,
    PricePoint,
    read_holdings,
    read_prices,
    read_targets,
)
from kr_stock_helper.dca import Contribution, DcaResult, simulate_dca
from kr_stock_helper.metrics import Drawdown, Summary, summarize
from kr_stock_helper.rebalance import RebalancePlan, Trade, plan_rebalance
from kr_stock_helper.tick import round_to_tick, tick_size

__version__ = "0.1.0"

__all__ = [
    "CsvFormatError",
    "Contribution",
    "DcaResult",
    "Drawdown",
    "Holding",
    "PricePoint",
    "RebalancePlan",
    "Summary",
    "Trade",
    "__version__",
    "plan_rebalance",
    "read_holdings",
    "read_prices",
    "read_targets",
    "round_to_tick",
    "simulate_dca",
    "summarize",
    "tick_size",
]
