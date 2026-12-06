"""Overnight financing ("swap") model.

A long CFD position pays (interest rate + broker markup) on its full value every
night; a short receives (rate - markup). Checked against a published retail quote:
long gold -$0.65 per ounce per night in late 2026 (model: about $0.69).
Policy-rate steps are approximate and typed in by hand.
"""
from __future__ import annotations

import bisect
import datetime as dt

MARKUP = 0.025


def _steps(*pairs):
    dates = [dt.date.fromisoformat(d) for d, _ in pairs]
    rates = [r / 100 for _, r in pairs]
    return lambda day: rates[max(bisect.bisect_right(dates, day) - 1, 0)]


USD = _steps(("2008-12-16", 0.12), ("2015-12-17", 0.37), ("2016-12-15", 0.62), ("2017-03-16", 0.87),
             ("2017-06-15", 1.12), ("2017-12-14", 1.37), ("2018-03-22", 1.62), ("2018-06-14", 1.87),
             ("2018-09-27", 2.12), ("2018-12-20", 2.37), ("2019-08-01", 2.12), ("2019-09-19", 1.87),
             ("2019-10-31", 1.62), ("2020-03-04", 1.12), ("2020-03-16", 0.09), ("2022-03-17", 0.33),
             ("2022-05-05", 0.83), ("2022-06-16", 1.58), ("2022-07-28", 2.33), ("2022-09-22", 3.08),
             ("2022-11-03", 3.83), ("2022-12-15", 4.33), ("2023-02-02", 4.58), ("2023-03-23", 4.83),
             ("2023-05-04", 5.08), ("2023-07-27", 5.33), ("2024-09-19", 4.83), ("2024-11-08", 4.58),
             ("2024-12-19", 4.33), ("2025-09-18", 4.08), ("2025-10-30", 3.83), ("2025-12-11", 3.58))
EUR = _steps(("2009-05-13", 0.25), ("2011-07-13", 0.75), ("2011-12-14", 0.25), ("2012-07-11", 0.0),
             ("2014-06-11", -0.1), ("2014-09-10", -0.2), ("2015-12-09", -0.3), ("2016-03-16", -0.4),
             ("2019-09-18", -0.5), ("2022-07-27", 0.0), ("2022-09-14", 0.75), ("2022-11-02", 1.5),
             ("2022-12-21", 2.0), ("2023-02-08", 2.5), ("2023-03-22", 3.0), ("2023-05-10", 3.25),
             ("2023-06-21", 3.5), ("2023-08-02", 3.75), ("2023-09-20", 4.0), ("2024-06-12", 3.75),
             ("2024-09-18", 3.5), ("2024-10-23", 3.25), ("2024-12-18", 3.0), ("2025-02-05", 2.75),
             ("2025-03-12", 2.5), ("2025-04-23", 2.25), ("2025-06-11", 2.0))
JPY = _steps(("2009-01-01", 0.1), ("2016-02-16", -0.1), ("2024-03-21", 0.1), ("2024-08-01", 0.25),
             ("2025-01-24", 0.5), ("2025-12-19", 0.75))
ZERO = lambda day: 0.0  # noqa: E731

# pair -> (rate earned on what a buyer holds, rate paid on what a buyer borrows)
LEGS = {"USDJPY": (USD, JPY), "EURUSD": (EUR, USD)}


def swap_model(pair: str, markup: float = MARKUP, scale: float = 1.0):
    earn, pay = LEGS.get(pair, (ZERO, USD))

    def swap(day, price, side):
        carry = pay(day) - earn(day)  # yearly cost of being long, before markup
        return scale * price * (side * carry + markup) / 360.0

    return swap
