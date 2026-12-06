"""Strike 90 (opening-range breakout + retest) backtest engine.

Rules follow strategies/strike90_spec.md. Bars are 1-minute BID bars for one
New York day, as (minute_from_0930, open, high, low, close). Costs are explicit:
a buy enters at the ask (bid + spread) and exits on the bid; a sell enters at
the bid and exits at the ask. So every trade pays one full spread, plus
`slip` on entry.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

OR_END = 15  # 09:45
CUTOFF = 90  # 11:00
EOD = 390  # 16:00


@dataclass(frozen=True)
class Params:
    partial: float = 0.5  # fraction closed at TP1 (1R); the stop then moves to entry
    cutoff: str = "hold"  # "hold" until 16:00, or "close" at 11:00
    strict_engulf: bool = True  # entry candle must engulf a prior opposite-colour candle
    body_ratio: float = 0.0  # 5m breakout candle: min body / range ("energetic")
    zone: float = 0.15  # retest zone, as a fraction of the opening range
    max_trades: int = 2
    flip_after_be: bool = True  # after a breakeven exit, allow the opposite side
    min_r_spreads: float = 3.0  # skip when the stop is closer than this many spreads
    tp2: float = 2.0
    stop_first: bool = True  # False = best case: a bar holding stop and target fills the target

    def label(self) -> str:
        return (f"partial={self.partial:g} {self.cutoff:5} "
                f"{'strict' if self.strict_engulf else 'loose '} body>={self.body_ratio:g}")


@dataclass(frozen=True)
class Trade:
    date: object
    side: int  # +1 buy, -1 sell
    entry_min: int
    exit_min: int
    risk: float  # stop distance in price
    r: float  # result in R
    outcome: str  # SL, BE, TP2, TIME
    cost_r: float  # spread + slippage as a fraction of R


def _five_minute(bars, start_idx):
    """Completed 5m candles from 09:45 to 11:00 as (end_minute, o, h, l, c)."""
    blocks: dict[int, list] = {}
    for b in bars[start_idx:]:
        if b[0] >= CUTOFF:
            break
        blocks.setdefault((b[0] - OR_END) // 5, []).append(b)
    out = []
    for k in sorted(blocks):
        g = blocks[k]
        if len(g) >= 3:
            out.append((OR_END + 5 * (k + 1), g[0][1], max(x[2] for x in g),
                        min(x[3] for x in g), g[-1][4]))
    return out


def run_day(date, bars, p: Params, spread: float, slip: float = 0.0) -> list[Trade]:
    opening = [b for b in bars if b[0] < OR_END]
    if len(opening) < 12:
        return []
    orh = max(b[2] for b in opening)
    orl = min(b[3] for b in opening)
    rng = orh - orl
    if rng <= 0:
        return []
    mid = (orh + orl) / 2
    zone = p.zone * rng
    start = len(opening)
    candles = _five_minute(bars, start)
    ci = 0
    trades: list[Trade] = []
    blocked: set[int] = set()  # sides already traded today
    bias = 0
    retested = False
    not_before = 0  # ignore 5m candles that ended before this minute
    i = start
    n = len(bars)
    while i < n:
        m, o, h, l, c = bars[i]
        if m >= CUTOFF:
            break
        # 5m candles that have closed by now set the bias.
        while ci < len(candles) and candles[ci][0] <= m:
            end, o5, h5, l5, c5 = candles[ci]
            ci += 1
            if end <= not_before or abs(c5 - o5) < p.body_ratio * (h5 - l5):
                continue
            new = 1 if c5 > orh else -1 if c5 < orl else 0
            if new and new not in blocked and new != bias:
                bias, retested = new, False
        if bias and i > start:
            level = orh if bias > 0 else orl
            body = (c - o) * bias  # positive when the candle moves with the trade
            # A strong full-body candle back through the level kills the setup.
            if (level - c) * bias > zone and h > l and -body >= 0.7 * (h - l):
                bias, retested = 0, False
            else:
                touch = l if bias > 0 else h
                if (touch - level) * bias <= zone:
                    retested = True
                po, pc = bars[i - 1][1], bars[i - 1][4]
                if p.strict_engulf:
                    engulf = (pc - po) * bias < 0 and (c - po) * bias > 0
                else:
                    engulf = (c - max(po, pc)) > 0 if bias > 0 else (c - min(po, pc)) < 0
                if retested and body > 0 and engulf and (c - level) * bias >= -zone:
                    entry = c + spread + slip if bias > 0 else c - slip
                    risk = (entry - mid) * bias
                    if risk > 0 and risk >= p.min_r_spreads * spread:
                        trade, i = _manage(date, bars, i + 1, bias, entry, mid, risk, p, spread, slip)
                        trades.append(trade)
                        blocked.add(bias)
                        if (trade.outcome != "BE" or not p.flip_after_be
                                or len(trades) >= p.max_trades):
                            break
                        bias, retested, not_before = 0, False, trade.exit_min
                        continue
        i += 1
    return trades


def _manage(date, bars, i, side, entry, stop, risk, p: Params, spread, slip):
    """Run one position from bar index i. Returns (Trade, index of the bar after exit)."""
    tp1 = entry + side * risk
    tp2 = entry + side * p.tp2 * risk
    off = spread if side < 0 else 0.0  # a sell exits at the ask
    left = 1.0
    realized = 0.0
    tp1_done = False
    entry_min = bars[i - 1][0]
    cost = (spread + slip) / risk

    def result(j, price, outcome):
        r = realized + left * (price - entry) * side / risk
        return Trade(date, side, entry_min, bars[j][0], risk, r, outcome, cost), j + 1

    for j in range(i, len(bars)):
        m, o, h, l, c = bars[j]
        if (p.cutoff == "close" and m >= CUTOFF) or m >= EOD:
            return result(j, o + off, "TIME")
        worst, best = (l, h) if side > 0 else (h + off, l + off)
        hit_stop = (worst - stop) * side <= 0
        gapped = (o + off - stop) * side <= 0  # opened beyond the stop: fills at the open
        target = tp2 if tp1_done else tp1
        lucky = not p.stop_first and not gapped and (best - target) * side >= 0
        if hit_stop and not lucky:  # stop first when a bar holds both
            return result(j, o + off if gapped else stop, "BE" if tp1_done else "SL")
        if not tp1_done and (best - tp1) * side >= 0:
            tp1_done = True
            realized += p.partial * 1.0
            left -= p.partial
            stop = entry
            if (best - tp2) * side >= 0:
                return result(j, tp2, "TP2")
            if hit_stop or (c + off - entry) * side <= 0:  # came all the way back inside the same bar
                return result(j, entry, "BE")
            continue
        if (best - tp2) * side >= 0:
            return result(j, tp2, "TP2")
    last = len(bars) - 1
    return result(last, bars[last][4] + off, "TIME")


def run(days: dict, p: Params, spread: float, slip: float = 0.0, years=None) -> list[Trade]:
    out: list[Trade] = []
    for date in sorted(days):
        if years is None or date.year in years:
            out.extend(run_day(date, days[date], p, spread, slip))
    return out


def stats(trades: list[Trade]) -> dict:
    n = len(trades)
    if not n:
        return {"n": 0, "net": 0.0, "exp": 0.0, "pf": 0.0, "win": 0.0, "t": 0.0, "dd": 0.0, "cost": 0.0}
    rs = [t.r for t in trades]
    net = sum(rs)
    mean = net / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0.0
    gain = sum(r for r in rs if r > 0)
    loss = -sum(r for r in rs if r < 0)
    eq = peak = dd = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "n": n, "net": net, "exp": mean, "pf": gain / loss if loss else float("inf"),
        "win": sum(r > 1e-9 for r in rs) / n, "t": mean / (sd / math.sqrt(n)) if sd else 0.0,
        "dd": dd, "cost": sum(t.cost_r for t in trades) / n,
    }
