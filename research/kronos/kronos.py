"""KRONOS: daily Keltner breakout with a chandelier trailing stop.

Independent engine for the audit. Bars are bid prices: a buy fills at the ask
(bid + spread) and exits on the bid; a sell is the mirror image.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Params:
    fast: int = 10
    slow: int = 200
    atr_n: int = 14
    k_entry: float = 1.5
    k_stop: float = 2.5
    hh_n: int = 22
    side: int = 1  # +1 = the spec (long only); -1 = the same rules mirrored for shorts
    regime: bool = True  # require close beyond the slow EMA
    trigger: bool = True  # require the Keltner breakout; False = enter whenever flat


@dataclass(frozen=True)
class Bars:
    date: np.ndarray  # datetime.date
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray


@dataclass(frozen=True)
class Trade:
    signal: dt.date
    entry: dt.date
    exit: dt.date
    bars: int
    risk: float  # stop distance in price
    r: float  # net result in R
    swap_r: float  # financing paid, in R
    open: bool = False  # still open at the end of the data, marked at the last close


def daily_bars(raw: pd.DataFrame, roll: str) -> Bars:
    """Daily bars from 1-minute bars stamped in New York time.
    "broker":   17:00 New York to 17:00, five bars a week (what an MT5 chart shows)
    "calendar": midnight to midnight, with a short Sunday-evening bar"""
    ts = raw["ts"] + pd.Timedelta(hours=7) if roll == "broker" else raw["ts"]
    if roll not in ("broker", "calendar"):
        raise ValueError(roll)
    g = raw.groupby(ts.dt.date)
    d = pd.DataFrame({"o": g["o"].first(), "h": g["h"].max(), "l": g["l"].min(), "c": g["c"].last(),
                      "n": g["o"].size()})
    if roll == "broker":
        d = d[d["n"] >= 60]  # drop holiday stubs
    return Bars(np.array(d.index), d["o"].to_numpy(), d["h"].to_numpy(), d["l"].to_numpy(), d["c"].to_numpy())


def ema(x: np.ndarray, n: int) -> np.ndarray:
    out = np.empty(len(x))
    out[0] = x[0]
    k = 2.0 / (n + 1.0)
    for i in range(1, len(x)):
        out[i] = x[i] * k + out[i - 1] * (1.0 - k)
    return out


def wilder_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> np.ndarray:
    tr = np.empty(len(c))
    tr[0] = h[0] - l[0]
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    out = np.empty(len(c))
    for i in range(len(c)):
        out[i] = tr[: i + 1].mean() if i < n else (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def signals(b: Bars, p: Params) -> np.ndarray:
    """True on bar i when the entry rule holds at its close."""
    s = p.side
    ok = np.ones(len(b.c), bool)
    if p.regime:
        ok &= s * (b.c - ema(b.c, p.slow)) > 0
    if p.trigger:
        ok &= s * (b.c - ema(b.c, p.fast)) > p.k_entry * wilder_atr(b.h, b.l, b.c, p.atr_n)
    return ok


def run(b: Bars, p: Params, spread: float = 0.0, swap=None, swap_per_bar: float = 0.0,
        years=None, entries: np.ndarray | None = None, warmup: int = 205):
    """Returns (trades, daily) where daily[i] is the result booked on bar i, in R.

    swap(date, price, side) -> cost per unit per night; charged for every calendar
    night held, which totals the same as a triple swap on Wednesdays.
    swap_per_bar is a flat cost per bar in the trade (the original script's model).
    `entries` replaces the entry rule with a given set of signal bars."""
    s = p.side
    atr = wilder_atr(b.h, b.l, b.c, p.atr_n)
    sig = signals(b, p) if entries is None else entries
    n = len(b.c)
    daily = np.zeros(n)
    trades: list[Trade] = []
    pos = None
    off_out = spread if s < 0 else 0.0  # a sell exits at the ask

    def book(i, price, still_open=False):
        nonlocal pos
        daily[i] += s * (price - pos["ref"]) / pos["r"]
        gross = s * (price - pos["entry"]) / pos["r"]
        trades.append(Trade(b.date[pos["si"]], b.date[pos["ei"]], b.date[i], i - pos["ei"] + 1, pos["r"],
                            gross - pos["swap"], pos["swap"], still_open))
        pos = None

    for i in range(warmup, n - 1):
        if pos is not None:
            cost = swap_per_bar
            if swap is not None and i > pos["ei"]:
                nights = (b.date[i] - b.date[i - 1]).days
                cost += nights * swap(b.date[i - 1], b.c[i - 1], s)
            pos["swap"] += cost / pos["r"]
            daily[i] -= cost / pos["r"]
            worst = b.l[i] if s > 0 else b.h[i] + off_out
            if s * (worst - pos["sl"]) <= 0:
                opened = b.o[i] + off_out
                book(i, opened if s * (opened - pos["sl"]) <= 0 else pos["sl"])  # a gap fills at the open
                continue
            daily[i] += s * (b.c[i] + off_out - pos["ref"]) / pos["r"]
            pos["ref"] = b.c[i] + off_out
            lo = max(pos["ei"], i - p.hh_n + 1)
            ext = b.h[lo: i + 1].max() if s > 0 else b.l[lo: i + 1].min()
            trail = ext - s * p.k_stop * atr[i]
            if s * (trail - pos["sl"]) > 0:
                pos["sl"] = trail
        if pos is None and sig[i] and (years is None or b.date[i].year in years):
            entry = b.o[i + 1] + (spread if s > 0 else 0.0)
            r = p.k_stop * atr[i]
            pos = {"entry": entry, "ref": entry, "sl": entry - s * r, "r": r, "si": i, "ei": i + 1, "swap": 0.0}
    if pos is not None:
        book(n - 1, b.c[n - 1] + off_out, still_open=True)
    return trades, daily


def stats(trades: list[Trade]) -> dict:
    rs = np.array([t.r for t in trades])
    n = len(rs)
    if n == 0:
        return {"n": 0, "net": 0.0, "exp": 0.0, "pf": 0.0, "win": 0.0, "t": 0.0, "dd": 0.0, "swap": 0.0, "best": 0.0}
    sd = rs.std(ddof=1) if n > 1 else 0.0
    loss = -rs[rs < 0].sum()
    eq = rs.cumsum()
    return {
        "n": n, "net": float(rs.sum()), "exp": float(rs.mean()),
        "pf": float(rs[rs > 0].sum() / loss) if loss else float("inf"),
        "win": float((rs > 0).mean()), "t": float(rs.mean() / (sd / math.sqrt(n))) if sd else 0.0,
        "dd": float((np.maximum.accumulate(np.maximum(eq, 0)) - eq).max()),
        "swap": float(sum(t.swap_r for t in trades)), "best": float(rs.max()),
    }


def curve_stats(ret: np.ndarray, per_year: float = 252.0) -> dict:
    """Sharpe, yearly return, worst drawdown and Calmar of a series of daily returns
    (fractions of the account, added up without compounding)."""
    eq = ret.cumsum()
    dd = float((np.maximum.accumulate(np.maximum(eq, 0)) - eq).max())
    ann = float(ret.mean() * per_year)
    sd = float(ret.std(ddof=1))
    return {"ann": ann, "sharpe": ann / (sd * math.sqrt(per_year)) if sd else 0.0, "dd": dd,
            "calmar": ann / dd if dd else 0.0}
