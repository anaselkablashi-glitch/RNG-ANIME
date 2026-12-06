"""Hand-built days that pin down the backtest engine's behaviour."""
import datetime as dt

import pytest

from strike90 import Params, run_day, stats

D = dt.date(2024, 3, 5)
P = Params(partial=0.0, min_r_spreads=0)


def day(*segments):
    """Build bars from (open, high, low, close) tuples, one per minute from 09:30."""
    return [(i, *s) for i, s in enumerate(segments)]


def flat(n, price):
    return [(price, price, price, price)] * n


# Opening range 100..110 (mid 105), then a 5m candle closing above at 112.
OPENING = [(105, 110, 100, 105)] + flat(14, 105)
BREAKOUT = [(105, 107, 105, 107), (107, 109, 107, 109), (109, 112, 109, 112),
            (112, 112, 111, 112), (112, 112.5, 111.5, 112)]
RETEST = [(112, 112, 110.5, 111)]  # red candle dipping into the zone (110 +/- 1.5)
ENGULF = [(111, 113, 110.8, 113)]  # green, closes above the red candle's open


def test_textbook_buy_reaches_tp2():
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, (113, 130, 113, 129), *flat(5, 129))
    (t,) = run_day(D, bars, P, spread=0.0)
    assert (t.side, t.outcome, t.entry_min) == (1, "TP2", 21)
    assert t.risk == pytest.approx(8.0)  # entry 113, stop at mid 105
    assert t.r == pytest.approx(2.0)


def test_spread_is_paid_once_on_a_buy_and_shrinks_the_result():
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, (113, 113, 104.9, 105))
    (t,) = run_day(D, bars, P, spread=0.5)
    assert t.risk == pytest.approx(8.5)  # bought at the ask, 113.5
    assert (t.outcome, t.r) == ("SL", pytest.approx(-1.0))
    assert t.cost_r == pytest.approx(0.5 / 8.5)


def test_sell_exits_at_the_ask():
    opening = [(105, 110, 100, 105)] + flat(14, 105)
    breakout = [(105, 105, 103, 103), (103, 103, 101, 101), (101, 101, 98, 98),
                (98, 99, 98, 98), (98, 98.5, 97.5, 98)]
    retest = [(98, 99.5, 98, 99)]  # green candle up into the zone (100 +/- 1.5)
    engulf = [(99, 99.2, 97, 97)]  # red, closes below the green candle's open
    # Bid low 81.4 means the ask reached 81.9: not yet the 81.0 target.
    bars = day(*opening, *breakout, *retest, *engulf, (97, 97, 81.4, 82), (82, 82, 80.4, 81),
               *flat(3, 81))
    (t,) = run_day(D, bars, P, spread=0.5)
    assert (t.side, t.risk) == (-1, pytest.approx(8.0))  # sold at bid 97, stop at 105
    assert (t.outcome, t.exit_min) == ("TP2", 23)  # filled only when the ASK touches 81
    assert t.r == pytest.approx(2.0)


def test_sell_stop_triggers_on_the_ask():
    opening = [(105, 110, 100, 105)] + flat(14, 105)
    breakout = [(105, 105, 103, 103), (103, 103, 101, 101), (101, 101, 98, 98),
                (98, 99, 98, 98), (98, 98.5, 97.5, 98)]
    bars = day(*opening, *breakout, (98, 99.5, 98, 99), (99, 99.2, 97, 97),
               (97, 104.6, 97, 104), *flat(3, 104))  # bid high 104.6 -> ask 105.1 >= stop 105
    (t,) = run_day(D, bars, P, spread=0.5)
    assert (t.outcome, t.r) == ("SL", pytest.approx(-1.0))


def test_no_entry_without_a_retest_or_without_engulfing():
    no_retest = day(*OPENING, *BREAKOUT, (112, 114, 112, 114), (114, 116, 113.9, 116), *flat(5, 116))
    assert run_day(D, no_retest, P, 0.0) == []
    weak = day(*OPENING, *BREAKOUT, *RETEST, (111, 111.8, 110.8, 111.5), *flat(5, 111.5))
    assert run_day(D, weak, P, 0.0) == []  # green, but does not close above the red open (112)


def test_wick_above_the_range_is_not_a_breakout():
    wick = [(105, 107, 105, 107), (107, 113, 107, 109), (109, 112, 108, 109),
            (109, 109.5, 108.5, 109), (109, 109.5, 108.5, 109.5)]  # closes 109.5, inside
    bars = day(*OPENING, *wick, *RETEST, *ENGULF, *flat(5, 113))
    assert run_day(D, bars, P, 0.0) == []


def test_energetic_filter_rejects_a_small_bodied_breakout():
    doji = [(111.6, 112, 105, 111), (111, 112, 110.5, 111.5), (111.5, 112, 111, 111.8),
            (111.8, 112, 111.5, 111.9), (111.9, 112.2, 111.7, 112)]  # body 0.4 of range 7.2
    bars = day(*OPENING, *doji, *RETEST, *ENGULF, *flat(5, 113))
    assert len(run_day(D, bars, Params(partial=0, min_r_spreads=0, body_ratio=0.0), 0.0)) == 1
    assert run_day(D, bars, Params(partial=0, min_r_spreads=0, body_ratio=0.5), 0.0) == []


def test_strong_candle_back_through_the_level_cancels_the_setup():
    slice_back = [(112, 112, 106, 106.2)]  # full-body red candle deep back inside
    bars = day(*OPENING, *BREAKOUT, *slice_back, (106.2, 113, 106, 113), *flat(5, 113))
    assert run_day(D, bars, P, 0.0) == []


def test_tp1_moves_stop_to_entry_and_partial_is_banked():
    after = [(113, 121.5, 113, 120), (120, 120, 112.9, 113)]  # TP1 at 121, then back to entry
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, *after, *flat(5, 113))
    (t,) = run_day(D, bars, Params(partial=0.5, min_r_spreads=0, flip_after_be=False), 0.0)
    assert (t.outcome, t.r) == ("BE", pytest.approx(0.5))
    (t,) = run_day(D, bars, Params(partial=0.0, min_r_spreads=0, flip_after_be=False), 0.0)
    assert (t.outcome, t.r) == ("BE", pytest.approx(0.0))


def test_stop_wins_when_one_bar_holds_both_stop_and_target():
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, (113, 130, 104, 120), *flat(5, 120))
    (t,) = run_day(D, bars, P, 0.0)
    assert (t.outcome, t.r) == ("SL", pytest.approx(-1.0))


def test_gap_through_the_stop_fills_at_the_open():
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, (101, 102, 100, 101), *flat(5, 101))
    (t,) = run_day(D, bars, P, 0.0)
    assert (t.outcome, t.r) == ("SL", pytest.approx(-1.5))


def test_close_at_1100_versus_hold_to_1600():
    drift = flat(68, 114) + flat(300, 118) + flat(5, 118)  # 09:52 .. past 16:00
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, *drift)
    (t,) = run_day(D, bars, Params(partial=0, min_r_spreads=0, cutoff="close"), 0.0)
    assert (t.outcome, t.exit_min, t.r) == ("TIME", 90, pytest.approx(5 / 8))
    (t,) = run_day(D, bars, Params(partial=0, min_r_spreads=0, cutoff="hold"), 0.0)
    assert (t.outcome, t.exit_min, t.r) == ("TIME", 390, pytest.approx(5 / 8))


def test_no_new_entries_from_1100():
    late = flat(70, 113) + RETEST + ENGULF + flat(5, 113)  # retest + engulf at 11:00, 11:01
    bars = day(*OPENING, *BREAKOUT, *late)
    assert bars[-7][0] == 90
    assert run_day(D, bars, P, 0.0) == []


def test_flip_to_the_other_side_after_a_breakeven_exit():
    be = [(113, 121.5, 113, 120), (120, 120, 112.9, 113)]
    down = [(113, 113, 108, 108), (108, 108, 104, 104), (104, 104, 99, 99),
            (99, 99, 98, 98), (98, 98.5, 97.5, 98)]  # minutes 24-28 ...
    # pad so the down move forms one aligned 5m candle (minutes 25-29)
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, *be, (113, 113, 113, 113), *down,
               (98, 99.5, 98, 99), (99, 99.2, 97, 97), (97, 97, 80, 81), *flat(5, 81))
    trades = run_day(D, bars, Params(partial=0.5, min_r_spreads=0), 0.0)
    assert [(t.side, t.outcome) for t in trades] == [(1, "BE"), (-1, "TP2")]
    one = run_day(D, bars, Params(partial=0.5, min_r_spreads=0, flip_after_be=False), 0.0)
    assert len(one) == 1


def test_stop_too_close_for_the_spread_is_skipped():
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, *flat(5, 113))
    assert run_day(D, bars, Params(min_r_spreads=3), spread=5.0) == []  # risk 13 < 3 spreads
    assert len(run_day(D, bars, Params(min_r_spreads=3), spread=2.0)) == 1


def test_stats():
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, (113, 130, 113, 129), *flat(5, 129))
    s = stats(run_day(D, bars, P, 0.0) * 3)
    assert (s["n"], s["net"], s["win"]) == (3, pytest.approx(6.0), 1.0)


def test_best_case_fills_the_target_when_a_bar_holds_both():
    # One bar after entry (113, stop 105, target 129) touches both 104 and 130.
    bars = day(*OPENING, *BREAKOUT, *RETEST, *ENGULF, (113, 130, 104, 113), *flat(3, 113))
    (worst,) = run_day(D, bars, P, spread=0.0)
    assert (worst.outcome, worst.r) == ("SL", pytest.approx(-1.0))
    (best,) = run_day(D, bars, Params(partial=0.0, min_r_spreads=0, stop_first=False), spread=0.0)
    assert (best.outcome, best.r) == ("TP2", pytest.approx(2.0))
