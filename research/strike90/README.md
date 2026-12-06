# Strike 90 audit (Bot 2, `bot-academy`)

Independent re-test of the Strike 90 opening-range strategy on ten years of
1-minute data. **Result: no edge. The production bot was not built.**

## The strategy as tested

- 09:30-09:45 New York opening range (high, low, midpoint).
- A 5-minute candle closes outside the range, price comes back to the broken
  level, and a 1-minute engulfing candle confirms. Enter on its close.
- Stop at the range midpoint, first target 1R (stop to entry), final target 2R.
- No new trades from 11:00. One opposite-side trade allowed after a breakeven exit.

Sixteen rule variants were tried (partial at 1R or not, close at 11:00 or hold
to 16:00, strict or loose engulfing, any breakout candle or body >= 50%).
The variant was chosen on 2016-2021 only, then run once on 2022-2025 and 2026.

## Result

Chosen variant per instrument, typical spread, in R per trade:

| Instrument | 2016-2021 | 2022-2025 (blind) | 2026 (blind) | 2022-2025 with zero spread |
|---|---|---|---|---|
| XAUUSD | -0.141 (1,096 trades) | -0.060 (720) | -0.057 (176) | +0.013 |
| EURUSD | -0.131 (1,261) | -0.083 (774) | -0.055 (188) | +0.011 |
| GBPUSD | -0.099 (1,022) | -0.057 (631) | -0.131 (141) | +0.071 |
| GER40 | -0.090 (947) | -0.114 (591) | -0.057 (157) | -0.024 |
| NAS100 | -0.067 (1,118) | -0.036 (717) | +0.082 (177) | +0.004 |

- With no trading costs at all, the result is zero within noise on every
  instrument (best t-statistic over 11 years: 1.7). There is no gross edge.
- The stop sits half an opening range away, so the spread costs 0.03 to 0.16R
  on every trade. With nothing to pay it from, every instrument loses.
- 0 of 16 variants make money on 2022-2025 at a typical spread on gold, EURUSD,
  GBPUSD or GER40; 4 of 16 on NAS100, none of them the one chosen in-sample.
- Six filters (buys only, sells only, with or against the opening candle,
  early entries, wide opening range) were tested the same way. None is
  positive in-sample after costs.
- Counting every doubtful 1-minute bar as a win instead of a loss changes
  the result by 0.001R.

Full numbers: `results.json`.

## Problems found in the first backtest (`strike90_10yr_walkforward.py`)

1. **Timestamps.** HistData stamps follow New York clock time, daylight saving
   included. The script treated them as fixed EST, so from March to November
   it tested 08:30-10:00 New York, not 09:30-11:00. `check_timestamps.py`
   shows the evidence per year.
2. **Costs.** It charged half the spread once. HistData prices are bid prices,
   so a round trip costs the full spread.
3. **Engulfing.** It did not require the previous candle to be the opposite
   colour, which is looser than the written spec.

Fixing these does not change the verdict: the strategy loses either way.

## Spreads assumed

| | tight | typical | wide |
|---|---|---|---|
| XAUUSD | $0.20 | $0.35 | $0.50 |
| EURUSD | 0.6 pip | 1.0 pip | 1.5 pip |
| GBPUSD | 0.9 pip | 1.4 pip | 2.0 pip |
| GER40, NAS100 | 1.0 pt | 1.5 pt | 2.5 pt |

## Reproduce

```
python download_histdata.py ZIP_DIR XAUUSD EURUSD GBPUSD GRXEUR NSXUSD
python check_timestamps.py ZIP_DIR XAUUSD
python audit.py ZIP_DIR results.json
python filters.py ZIP_DIR
python -m pytest test_strike90.py
```

Data: HistData.com free 1-minute bars (`GRXEUR` is GER40, `NSXUSD` is NAS100).
It is not your broker's feed, and the two index series are thin before 2019.
