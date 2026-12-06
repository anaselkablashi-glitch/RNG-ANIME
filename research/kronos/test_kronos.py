import datetime as dt

import numpy as np
import pytest

from kronos import Bars, Params, ema, run, signals, wilder_atr

P = Params(fast=2, slow=3, atr_n=2, k_entry=0.25, k_stop=2.0, hh_n=3)


def bars(rows, start=dt.date(2024, 1, 1)):
    a = np.array(rows, float)
    days = np.array([start + dt.timedelta(days=i) for i in range(len(rows))])
    return Bars(days, a[:, 0], a[:, 1], a[:, 2], a[:, 3])


FLAT = [(100, 101, 99, 100)] * 4
BREAK = [(100, 106, 100, 106)]  # closes far above the fast EMA: signal


def test_ema_and_wilder_atr_by_hand():
    assert ema(np.array([1.0, 2.0, 3.0]), 3) == pytest.approx([1.0, 1.5, 2.25])
    h, l, c = np.array([10.0, 12, 11, 15]), np.array([8.0, 9, 10, 11]), np.array([9.0, 11, 10.5, 14])
    # true ranges 2, 3, 1, 4.5 -> mean 2, mean 2.5, then (2.5 + 1) / 2, then (1.75 + 4.5) / 2
    assert wilder_atr(h, l, c, 2) == pytest.approx([2.0, 2.5, 1.75, 3.125])


def test_enters_at_the_next_open_with_the_stop_from_the_signal_bar():
    b = bars(FLAT + BREAK + [(107, 108, 106.5, 107.5), (107.5, 108, 107, 107.5), (107.5, 108, 107, 107.5)])
    assert np.flatnonzero(signals(b, P))[0] == 4
    atr = wilder_atr(b.h, b.l, b.c, 2)[4]
    (t,), _ = run(b, P, spread=0.5, warmup=3)
    assert t.signal == b.date[4] and t.entry == b.date[5]
    assert t.risk == pytest.approx(2.0 * atr)
    assert t.open and t.r == pytest.approx((107.5 - 107.5) / t.risk)  # bought at 107 + 0.5


def test_stop_fills_at_the_stop_and_a_gap_fills_at_the_open():
    base = FLAT + BREAK
    risk = 2.0 * wilder_atr(*[np.array(x, float) for x in zip(*[(r[1], r[2], r[3]) for r in base])], 2)[4]
    hit = bars(base + [(107, 107, 107 - risk - 1, 100), FLAT[0], FLAT[0]])
    (t,), _ = run(hit, P, warmup=3)
    assert t.r == pytest.approx(-1.0) and not t.open
    gap = bars(base + [(107, 107.5, 106.5, 107), (90, 91, 89, 90), FLAT[0]])
    (t,), _ = run(gap, P, warmup=3)
    assert t.r == pytest.approx((90 - 107) / risk)


def test_trailing_stop_only_ratchets_up_and_uses_closed_bars_only():
    up = [(107 + 3 * k, 110 + 3 * k, 106.5 + 3 * k, 109.5 + 3 * k) for k in range(6)]
    b = bars(FLAT + BREAK + up + [(125, 125, 100, 101), FLAT[0]])
    (t,), daily = run(b, P, warmup=3)
    assert t.exit == b.date[11] and t.r > 1.0  # stopped on the trail, well above entry
    assert daily.sum() == pytest.approx(t.r)
    # The stop used on bar 11 was set at the close of bar 10: 3-bar high minus 2 ATR.
    atr10 = wilder_atr(b.h, b.l, b.c, 2)[10]
    assert t.r == pytest.approx((b.h[8:11].max() - 2.0 * atr10 - 107) / t.risk)


def test_no_lookahead_changing_later_bars_leaves_earlier_trades_alone():
    rng = np.random.default_rng(1)
    c = 100 + rng.normal(0.2, 2, 400).cumsum()
    rows = [(x - 0.3, x + 1.5, x - 1.5, x) for x in c]
    full = bars(rows)
    cut = bars(rows[:300] + [(50, 51, 49, 50)] * 100)
    a = [t for t in run(full, P, warmup=10)[0] if t.exit < full.date[299]]
    z = [t for t in run(cut, P, warmup=10)[0] if t.exit < cut.date[299]]
    assert a and a == z


def test_financing_counts_calendar_nights_and_short_is_the_mirror():
    b = bars(FLAT + BREAK + [(107, 108, 106.5, 107.5)] * 4)
    (t,), _ = run(b, P, swap=lambda day, price, side: 0.1, warmup=3)
    assert t.swap_r == pytest.approx(2 * 0.1 / t.risk)  # two nights between the three bars held
    down = bars([(200 - r[0], 200 - r[2], 200 - r[1], 200 - r[3]) for r in FLAT + BREAK + [(107, 107, 60, 61), FLAT[0]]])
    (s,), _ = run(down, Params(**{**P.__dict__, "side": -1}), warmup=3)
    (l,), _ = run(bars(FLAT + BREAK + [(107, 107, 60, 61), FLAT[0]]), P, warmup=3)
    assert s.r == pytest.approx(l.r)
