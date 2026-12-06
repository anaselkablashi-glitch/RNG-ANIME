"""Walk-forward audit of Strike 90.

usage: python audit.py ZIP_DIR OUT_JSON
In-sample 2016-2021 picks the rule variant; 2022-2025 and 2026 are then run
once with that variant frozen.
"""
from __future__ import annotations

import itertools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from data import cached_raw, sessions, to_new_york
from strike90 import Params, run, stats

IS = range(2016, 2022)
OOS = range(2022, 2026)
HOLD = range(2026, 2027)

# Spread per instrument in price units: none / tight / typical / wide.
SPREADS = {
    "XAUUSD": (0.0, 0.20, 0.35, 0.50),
    "EURUSD": (0.0, 0.00006, 0.00010, 0.00015),
    "GBPUSD": (0.0, 0.00009, 0.00014, 0.00020),
    "GRXEUR": (0.0, 1.0, 1.5, 2.5),
    "NSXUSD": (0.0, 1.0, 1.5, 2.5),
}
COSTS = ("none", "tight", "typical", "wide")
GRID = [Params(partial=a, cutoff=b, strict_engulf=c, body_ratio=d)
        for a, b, c, d in itertools.product((0.0, 0.5), ("hold", "close"), (True, False), (0.0, 0.5))]

_DAYS: dict = {}


def days_for(zip_dir: str, pair: str, stamps: str = "ny") -> dict:
    key = (pair, stamps)
    if key not in _DAYS:
        _DAYS[key] = sessions(to_new_york(cached_raw(Path(zip_dir), pair), stamps))
    return _DAYS[key]


def brief(trades) -> dict:
    s = stats(trades)
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()}


def audit_pair(args) -> dict:
    zip_dir, pair = args
    days = days_for(zip_dir, pair)
    typical = SPREADS[pair][2]
    out = {"pair": pair, "days": {str(y): sum(d.year == y for d in days) for y in range(2016, 2027)}}

    # Phase 1: every variant, in-sample only, at the typical spread.
    table = []
    for p in GRID:
        table.append({"variant": p.label(),
                      "is": brief(run(days, p, typical, years=IS)),
                      "is_free": brief(run(days, p, 0.0, years=IS))})
    best_i = max(range(len(GRID)), key=lambda i: table[i]["is"]["exp"])
    best = GRID[best_i]
    out["in_sample"] = table
    out["winner"] = best.label()

    # Phase 2: the frozen winner on untouched years, at each cost level.
    out["frozen"] = {
        cost: {
            "is": brief(run(days, best, sp, years=IS)),
            "oos": brief(run(days, best, sp, years=OOS)),
            "hold": brief(run(days, best, sp, years=HOLD)),
        } for cost, sp in zip(COSTS, SPREADS[pair])
    }
    out["by_year"] = {str(y): brief(run(days, best, typical, years=(y,))) for y in range(2016, 2027)}
    # For transparency only (not used to choose anything): every variant out-of-sample.
    out["oos_all_variants"] = [{"variant": p.label(), "oos": brief(run(days, p, typical, years=OOS)),
                                "oos_free": brief(run(days, p, 0.0, years=OOS))} for p in GRID]
    return out


def reproduce(zip_dir: str) -> dict:
    """Antigravity's setup as closely as this engine allows: 50% partial, hold
    to 16:00, loose engulfing, body >= 0.35, one trade a day, and its effective
    cost (half of $0.35, because it charged half the spread once per trade)."""
    p = Params(partial=0.5, cutoff="hold", strict_engulf=False, body_ratio=0.35, max_trades=1,
               flip_after_be=False, min_r_spreads=5.0)
    res = {}
    for stamps in ("est", "ny"):
        days = days_for(zip_dir, "XAUUSD", stamps)
        res[stamps] = {"is": brief(run(days, p, 0.175, years=IS)),
                       "oos": brief(run(days, p, 0.175, years=OOS)),
                       "is_full_cost": brief(run(days, p, 0.35, years=IS)),
                       "oos_full_cost": brief(run(days, p, 0.35, years=OOS))}
    return res


def main() -> None:
    zip_dir, out_path = sys.argv[1], sys.argv[2]
    pairs = [p for p in SPREADS if list(Path(zip_dir).glob(f"{p}_*.zip"))]
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(audit_pair, [(zip_dir, p) for p in pairs]))
    report = {"reproduction_xauusd": reproduce(zip_dir), "pairs": results}
    Path(out_path).write_text(json.dumps(report, indent=1))

    def line(tag, s):
        return (f"{tag:16} n={s['n']:5d} win={s['win']*100:5.1f}% exp={s['exp']:+.3f}R "
                f"net={s['net']:+8.1f}R pf={s['pf']:.2f} t={s['t']:+.1f} cost={s['cost']:.3f}R")

    r = report["reproduction_xauusd"]
    print("== Reproduction of Antigravity's XAUUSD run (their reported: IS -91.0R / 951 trades, OOS -40.1R / 712)")
    for stamps, label in (("est", "stamps read as fixed EST (their way)"), ("ny", "stamps read as New York time")):
        print(" ", label)
        for k in ("is", "oos", "is_full_cost", "oos_full_cost"):
            print("   ", line(k, r[stamps][k]))
    for res in results:
        print(f"\n== {res['pair']}  (in-sample winner: {res['winner']})")
        ranked = sorted(res["in_sample"], key=lambda x: -x["is"]["exp"])
        for row in ranked[:3] + ranked[-1:]:
            print("  IS ", line(row["variant"][:16], row["is"]), "| free exp", f"{row['is_free']['exp']:+.3f}")
        for cost in COSTS:
            f = res["frozen"][cost]
            print(f"  [{cost:7}]", line("IS 2016-21", f["is"]))
            print(f"  [{cost:7}]", line("OOS 2022-25", f["oos"]))
            print(f"  [{cost:7}]", line("HOLD 2026", f["hold"]))
        print("  by year (typical):", " ".join(f"{y}:{v['net']:+.0f}R" for y, v in res["by_year"].items()))
        pos = sum(v["oos"]["exp"] > 0 for v in res["oos_all_variants"])
        print(f"  variants profitable out-of-sample at typical cost: {pos}/{len(GRID)};",
              f"with zero cost: {sum(v['oos_free']['exp'] > 0 for v in res['oos_all_variants'])}/{len(GRID)}")


if __name__ == "__main__":
    main()
