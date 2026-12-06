"""KRONOS audit. usage: python audit.py ZIP_DIR OUT_JSON"""
from __future__ import annotations

import itertools
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "strike90"))
from data import cached_raw  # noqa: E402

from costs import swap_model  # noqa: E402
from kronos import Params, curve_stats, daily_bars, run, stats  # noqa: E402

IS, OOS = range(2016, 2022), range(2022, 2026)
SPEC = Params()
SPREAD = {"XAUUSD": 0.50, "XAGUSD": 0.03, "WTIUSD": 0.04, "NSXUSD": 1.5, "SPXUSD": 0.6,
          "USDJPY": 0.012, "EURUSD": 0.0001}


def line(tag, s):
    return (f"{tag:30} n={s['n']:3d} win={s['win'] * 100:5.1f}% net={s['net']:+7.2f}R exp={s['exp']:+.3f}R "
            f"pf={s['pf']:5.2f} t={s['t']:+.2f} dd={s['dd']:.2f}R swap={s['swap']:.2f}R best={s['best']:+.2f}R")


def cut(b, lo, hi):
    """Bars from year `lo` to year `hi` inclusive."""
    keep = np.array([lo <= d.year <= hi for d in b.date])
    return type(b)(*(getattr(b, f)[keep] for f in ("date", "o", "h", "l", "c")))


def year_slice(b, daily, years):
    m = np.array([d.year in years for d in b.date])
    return daily[m], m


def main() -> None:
    zip_dir, out_path = Path(sys.argv[1]), sys.argv[2]
    raw = cached_raw(zip_dir, "XAUUSD")
    cal, brk = daily_bars(raw, "calendar"), daily_bars(raw, "broker")
    swap = swap_model("XAUUSD")
    rep: dict = {}

    print("== 1. Reproduction: calendar-day bars from 2016, $0.50 spread, $0.25 per bar (their setup)")
    print("   reported: IS 24 trades +4.56R pf 1.63 | OOS 24 trades +14.35R pf 3.21")
    theirs = cut(cal, 2016, 2025)
    for tag, yrs in (("IS 2016-21", IS), ("OOS 2022-25", OOS)):
        tr = [t for t in run(theirs, SPEC, 0.50, swap_per_bar=0.25, years=yrs)[0] if not t.open]
        print("  ", line(tag, stats(tr)))
        rep[f"repro_{tag}"] = stats(tr)

    print("\n== 2. Same rules, what changes when each assumption is made realistic (2016-2025 data unless noted)")
    setups = {
        "their setup": (theirs, dict(swap_per_bar=0.25)),
        "+ real financing": (theirs, dict(swap=swap)),
        "+ broker 5-day bars": (cut(brk, 2016, 2025), dict(swap=swap)),
        "+ indicators warmed from 2009": (brk, dict(swap=swap)),
    }
    for name, (b, kw) in setups.items():
        for tag, yrs in (("IS", IS), ("OOS", OOS)):
            s = stats(run(b, SPEC, 0.50, years=yrs, **kw)[0])
            print("  ", line(f"{name} {tag}", s))
            rep[f"{name} {tag}"] = s

    print("\n== 3. Realistic base case (broker bars, full history, $0.50 spread, real financing): every trade 2022-2025")
    base, daily = run(brk, SPEC, 0.50, swap=swap, years=range(2010, 2027))
    for t in base:
        if t.entry.year in OOS:
            print(f"   {t.entry} -> {t.exit} {t.bars:3d} bars  {t.r:+6.2f}R  (financing {t.swap_r:.2f}R){' OPEN' if t.open else ''}")
    oos = sorted((t.r for t in base if t.signal.year in OOS), reverse=True)
    print(f"   OOS total {sum(oos):+.2f}R; without the best trade {sum(oos[1:]):+.2f}R; without the best two {sum(oos[2:]):+.2f}R")
    print("   by year:", " ".join(f"{y}:{sum(t.r for t in base if t.signal.year == y):+.1f}R" for y in range(2010, 2027)))
    for tag, yrs in (("2010-2015 (incl. bear)", range(2010, 2016)), ("2011-2015 bear", range(2011, 2016)),
                     ("IS 2016-21", IS), ("OOS 2022-25", OOS), ("2026", (2026,)), ("all 2010-2026", range(2010, 2027))):
        s = stats([t for t in base if t.signal.year in yrs])
        print("  ", line(tag, s))
        rep[f"base {tag}"] = s

    print("\n== 4. Financing sensitivity (base case): net R by period")
    for name, kw in (("no financing", {}), ("flat $0.25 per bar", dict(swap_per_bar=0.25)),
                     ("rate + 2.5% markup", dict(swap=swap)), ("rate + 4% markup", dict(swap=swap_model("XAUUSD", 0.04)))):
        tr = run(brk, SPEC, 0.50, years=range(2010, 2027), **kw)[0]
        parts = [f"{tag} {stats([t for t in tr if t.signal.year in yrs])['net']:+6.2f}R"
                 for tag, yrs in (("2010-15", range(2010, 2016)), ("IS", IS), ("OOS", OOS), ("2026", (2026,)))]
        print(f"   {name:22}", " | ".join(parts))
    print("   spread $0.35 / $0.50 / $0.75 / $1.50, OOS net:",
          " / ".join(f"{stats(run(brk, SPEC, sp, swap=swap, years=OOS)[0])['net']:+.2f}R" for sp in (0.35, 0.5, 0.75, 1.5)))

    print("\n== 5. Versus buy-and-hold gold (KRONOS at 1% of the account per R; both without compounding)")
    ret = np.zeros(len(brk.c))
    ret[1:] = brk.c[1:] / brk.c[:-1] - 1
    fin = np.array([swap(d, c, 1) / c * 1.0 for d, c in zip(brk.date, brk.c)])  # per night, as a fraction
    held = (daily != 0)
    for tag, yrs in (("2011-2015", range(2011, 2016)), ("2016-2021", IS), ("2022-2025", OOS), ("2010-2026", range(2010, 2027))):
        k, m = year_slice(brk, daily, yrs)
        ks, bs = curve_stats(k * 0.01), curve_stats(ret[m])
        bf = curve_stats(ret[m] - fin[m] * 365 / 252)
        corr = float(np.corrcoef(k, ret[m])[0, 1])
        print(f"   {tag}: KRONOS {ks['ann'] * 100:+5.1f}%/yr sharpe {ks['sharpe']:+.2f} maxDD {ks['dd'] * 100:4.1f}% calmar {ks['calmar']:.2f} "
              f"in market {held[m].mean() * 100:.0f}% corr {corr:.2f}"
              f" | gold {bs['ann'] * 100:+5.1f}%/yr sharpe {bs['sharpe']:+.2f} maxDD {bs['dd'] * 100:4.1f}% calmar {bs['calmar']:.2f}"
              f" | gold as CFD sharpe {bf['sharpe']:+.2f}")
        rep[f"bh {tag}"] = {"kronos": ks, "gold": bs, "gold_cfd": bf, "corr": corr}
    # Timing skill beyond simply being long gold: intercept of KRONOS daily R on gold's daily return.
    for tag, yrs in (("2016-2021", IS), ("2022-2025", OOS), ("2010-2026", range(2010, 2027))):
        k, m = year_slice(brk, daily, yrs)
        x = np.column_stack([np.ones(m.sum()), ret[m]])
        coef, *_ = np.linalg.lstsq(x, k, rcond=None)
        resid = k - x @ coef
        se = np.sqrt(resid.var(ddof=2) * np.linalg.inv(x.T @ x)[0, 0])
        print(f"   {tag}: alpha {coef[0] * 252:+.2f}R/yr (t={coef[0] / se:+.2f}) after removing gold's own move")
        rep[f"alpha {tag}"] = {"alpha_r_per_year": float(coef[0] * 252), "t": float(coef[0] / se)}

    print("\n== 6. Does the entry rule add anything? Random entries with the same stop and trail (base case costs)")
    rng = np.random.default_rng(7)
    ema_ok = run.__globals__["signals"](brk, replace(SPEC, trigger=False))
    for tag, yrs in (("IS 2016-21", IS), ("OOS 2022-25", OOS), ("2010-2026", range(2010, 2027))):
        real = stats([t for t in base if t.signal.year in yrs])
        in_yrs = np.array([d.year in yrs for d in brk.date])
        flat_days = max((in_yrs & ~held).sum(), 1)
        for name, pool in (("any day", in_yrs), ("only above EMA200", in_yrs & ema_ok)):
            prob = min(1.0, real["n"] / max((pool & ~held).sum(), 1))
            exps, nets = [], []
            for _ in range(1000):
                tr = run(brk, SPEC, 0.50, swap=swap, entries=pool & (rng.random(len(pool)) < prob))[0]
                st = stats(tr)
                exps.append(st["exp"]); nets.append(st["net"])
            exps, nets = np.array(exps), np.array(nets)
            print(f"   {tag:11} KRONOS exp {real['exp']:+.3f}R net {real['net']:+6.2f}R | random ({name:17}) "
                  f"median exp {np.median(exps):+.3f}R, net {np.median(nets):+6.2f}R; "
                  f"KRONOS beats {100 * (exps < real['exp']).mean():.0f}% on R per trade")
            rep[f"random {tag} {name}"] = {"kronos_exp": real["exp"], "median_exp": float(np.median(exps)),
                                           "pct_beaten": float((exps < real["exp"]).mean())}
        always = stats(run(brk, replace(SPEC, trigger=False), 0.50, swap=swap, years=yrs)[0])
        print("  ", line(f"{tag} no trigger, EMA200 only", always))

    print("\n== 7. Parameter neighbours (base case): entry k x stop k x lookback x fast EMA = 54 variants")
    grid = [replace(SPEC, k_entry=a, k_stop=b, hh_n=c, fast=d)
            for a, b, c, d in itertools.product((1.0, 1.5, 2.0), (2.0, 2.5, 3.0), (15, 22, 30), (10, 20))]
    res = []
    for p in grid:
        tr = run(brk, p, 0.50, swap=swap, years=range(2010, 2027))[0]
        res.append((p, *(stats([t for t in tr if t.signal.year in yrs]) for yrs in (IS, OOS, range(2010, 2016)))))
    for i, tag in ((1, "IS 2016-21"), (2, "OOS 2022-25"), (3, "2010-2015")):
        nets = np.array([r[i]["net"] for r in res])
        spec = next(r[i]["net"] for r in res if r[0] == SPEC)
        print(f"   {tag}: spec {spec:+.2f}R | all variants min {nets.min():+.2f} median {np.median(nets):+.2f} "
              f"max {nets.max():+.2f} | profitable {int((nets > 0).sum())}/{len(nets)} | spec rank {int((nets > spec).sum()) + 1}/{len(nets)}")
    rep["grid"] = [{"k_entry": r[0].k_entry, "k_stop": r[0].k_stop, "hh_n": r[0].hh_n, "fast": r[0].fast,
                    "is": r[1]["net"], "oos": r[2]["net"], "pre": r[3]["net"]} for r in res]

    print("\n== 8. Same four rules on other markets (broker bars, spread + financing; years = each market's full history)")
    pooled = []
    for pair in SPREAD:
        if not list(zip_dir.glob(f"{pair}_*.zip")):
            continue
        b = brk if pair == "XAUUSD" else daily_bars(cached_raw(zip_dir, pair), "broker")
        if pair == "WTIUSD":
            b = cut(b, 2000, 2023)  # HistData publishes no oil data for 2024 to mid-2026
        first = b.date[205].year + 1
        sw = swap_model(pair)
        for side, name in ((1, "long (spec)"), (-1, "short mirror")):
            p = replace(SPEC, side=side)
            gross = stats(run(b, p, 0.0)[0])
            tr = run(b, p, SPREAD[pair], swap=sw)[0]
            net = stats(tr)
            bits = " ".join(f"{tag} {stats([t for t in tr if t.signal.year in yrs])['net']:+6.1f}R"
                            for tag, yrs in (("<=2015", range(2000, 2016)), ("16-21", IS), ("22-25", OOS)))
            print(f"   {pair} {name:12} from {first}: n={net['n']:3d} gross {gross['net']:+6.1f}R net {net['net']:+6.1f}R "
                  f"exp {net['exp']:+.3f}R t={net['t']:+.2f} | {bits}")
            rep[f"{pair} {name}"] = {"gross": gross, "net": net}
            if side == -1 and net["n"]:
                worst = min(tr, key=lambda t: t.r)
                if worst.r < -3:
                    print(f"      worst short: {worst.entry} -> {worst.exit} {worst.r:+.1f}R")
            if pair != "XAUUSD" and side == 1:
                pooled += tr
    print("  ", line("pooled long, excluding gold", stats(pooled)))
    rep["pooled_ex_gold"] = stats(pooled)
    Path(out_path).write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
