"""Two extra checks on Strike 90.

usage: python filters.py ZIP_DIR

1. Best case: no spread at all and every doubtful bar counted as a win.
2. Six common-sense filters, chosen before looking at any result. A filter
   counts only if it is clearly positive in 2016-2021 (t > 2 after costs) and
   then stays positive in 2022-2025.
"""
from __future__ import annotations

import statistics
import sys
from dataclasses import replace
from pathlib import Path

from audit import GRID, IS, OOS, SPREADS, days_for
from strike90 import OR_END, Params, run, stats

BASE = Params(partial=0.5, cutoff="close", strict_engulf=True, body_ratio=0.0)


def or_direction(days, date) -> int:
    bars = [b for b in days[date] if b[0] < OR_END]
    return 1 if bars[-1][4] > bars[0][1] else -1


def filters(days, trades):
    """name -> trades kept. `wide` compares each stop with the median of the
    previous 20 traded days, so it uses nothing from the future."""
    risks, wide = [], set()
    for t in trades:
        if len(risks) >= 20 and t.risk > statistics.median(risks[-20:]):
            wide.add(id(t))
        risks.append(t.risk)
    return {
        "all trades": trades,
        "buys only": [t for t in trades if t.side > 0],
        "sells only": [t for t in trades if t.side < 0],
        "with opening candle": [t for t in trades if t.side == or_direction(days, t.date)],
        "against opening candle": [t for t in trades if t.side != or_direction(days, t.date)],
        "entry before 10:15": [t for t in trades if t.entry_min < 45],
        "wide opening range": [t for t in trades if id(t) in wide],
    }


def row(s) -> str:
    return f"n={s['n']:5d} exp={s['exp']:+.3f}R t={s['t']:+.1f}"


def main() -> None:
    zip_dir = sys.argv[1]
    survivors = []
    for pair in SPREADS:
        if not list(Path(zip_dir).glob(f"{pair}_*.zip")):
            continue
        days = days_for(zip_dir, pair)
        typical = SPREADS[pair][2]
        print(f"\n== {pair}")
        best = max((stats(run(days, replace(p, stop_first=False), 0.0, years=range(2016, 2027))) for p in GRID),
                   key=lambda s: s["exp"])
        worst = max((stats(run(days, p, 0.0, years=range(2016, 2027))) for p in GRID), key=lambda s: s["exp"])
        print(f"  best variant 2016-2026, zero cost, stop-first : {row(worst)}")
        print(f"  best variant 2016-2026, zero cost, best case  : {row(best)}")
        ins = filters(days, run(days, BASE, typical, years=IS))
        out = filters(days, run(days, BASE, typical, years=OOS))
        for name in ins:
            a, b = stats(ins[name]), stats(out[name])
            flag = ""
            if a["t"] > 2:
                flag = "  <- passes in-sample"
                if b["exp"] > 0:
                    flag += " AND out-of-sample"
                    survivors.append((pair, name))
            print(f"  {name:24} IS {row(a)} | OOS {row(b)}{flag}")
    print("\nFilters that pass both periods after costs:", survivors or "none")


if __name__ == "__main__":
    main()
