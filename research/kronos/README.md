# KRONOS audit (Bot 3, `bot-research`)

Independent re-test of the daily Keltner breakout with a chandelier trailing
stop on gold. **Verdict: MODIFY. The bot has not been built.**

The code is honest and the gold result is sturdier than expected, but the
evidence is one market and 57 trades in 17 years, and the headline numbers
oversell it.

## What holds up

- **No lookahead, no fill bugs.** My own engine reproduces the reported
  numbers to the cent: 24 trades, +4.56R, PF 1.63 in 2016-2021 and 24 trades,
  +14.35R, PF 3.21 in 2022-2025. EMA and Wilder ATR are correct. Signals use
  the closed bar, entries the next open, and a gap through the stop fills at
  the open.
- **Not a knife-edge.** 54 neighbouring settings (entry 1.0-2.0 ATR, stop
  2.0-3.0 ATR, lookback 15-30, fast EMA 10/20) are all profitable in
  2010-2015, 2016-2021 and 2022-2025.
- **Spread does not matter.** $0.35 to $1.50 moves 2022-2025 by 0.3R.
- **The bear market did no damage.** 2011-2015: 10 trades, +5.5R, none at all
  in 2013 and 2014. 2010-2015 and 2026 were never used to design the rules
  and both are positive (+3.1R on 16 trades, +2.8R on 2 trades).
- **The entry rule beats random entries** with the same stop and trail in 98%
  of 1,000 simulations over 2010-2026.

## Realistic base case

Broker daily bars (17:00 New York roll, five a week), indicators warmed up
from 2009, $0.50 spread, financing at interest rate + 2.5%.

| Period | Trades | Net | Per trade | t-stat |
|---|---|---|---|---|
| 2010-2015 | 16 | +3.1R | +0.20R | 0.7 |
| 2016-2021 | 21 | +10.7R | +0.51R | 1.9 |
| 2022-2025 | 18 | +13.8R | +0.77R | 1.7 |
| 2026 to November | 2 | +2.8R | | |
| All | 57 | +30.5R | +0.54R | 2.8 |

## What does not hold up

1. **Two trades carry 2022-2025.** March 2024 (+4.4R) and September 2025
   (+7.1R) make 11.5 of the 13.8R. Without them four years earn +2.4R.
2. **It did not beat holding gold in 2022-2025.** Sharpe 1.14 against 1.42
   for gold itself. Over 2010-2026 it is better (0.77 against 0.53) because
   it sat out 2013-2015.
3. **It does not generalise.** Same rules, long only, net of costs:

   | Market | Trades | Net | t-stat |
   |---|---|---|---|
   | Silver | 59 | +14.1R | 1.5 |
   | USDJPY | 55 | +9.7R (all of it before 2016) | 1.1 |
   | Oil (to 2023) | 34 | +0.1R | 0.0 |
   | S&P 500 | 46 | +0.1R | 0.0 |
   | Nasdaq 100 | 63 | -2.4R | -0.4 |
   | EURUSD | 47 | -8.2R | -1.8 |
   | All six pooled | 304 | +13.4R (+0.04R a trade) | 0.8 |

   Mirrored for shorts it loses on gold (-5.1R on 43 trades).
4. **The 2022-2025 test was not blind.** `kronos_10yr_walkforward.py` ran a
   4-hour family of six variants through 2022-2025 first; the daily version
   came after, and about ten models were tried in total.
5. **Financing is understated.** $0.25 per ounce per night was right for
   2016-2021. A retail quote in late 2026 is $0.65. Modelled properly it costs
   2.4R over 2022-2025, not 1.0R. It does not change the verdict.
6. **The bars are not the bars the bot will see.** The script builds
   midnight-to-midnight days with a short Sunday bar (six a week). Most MT5
   servers show five. Results are positive both ways, but the trades differ:
   2016-2021 is +4.6R on one and +10.7R on the other.
7. **1% risk cannot be traded on a small account.** In 2026 the stop averages
   $298 per ounce, so the smallest gold position (0.01 lot) risks about $300.
8. **The return is small.** About four trades a year. At 1% risk that was
   +1.8% a year over 2010-2026 and +3.4% a year in 2022-2025, with a 3.5%
   worst drawdown.

## Changes required before coding

1. Define the rules on the broker's own daily bars and have the bot refuse to
   run if the server does not roll at 17:00 New York.
2. Settle sizing: a demo balance of $30,000 or more for 1% risk, or a stated
   higher risk per trade, plus a rule to skip a trade when the smallest lot
   exceeds the allowed risk.
3. Replace the claims in the spec: expect roughly +0.2R to +0.5R a trade and
   four trades a year; drop "blind out-of-sample".
4. Read the long swap from the broker's symbol specification at start-up.
5. Gold only. Nothing here supports adding other markets.
6. A stop rule for the forward test, set before it starts.

## Reproduce

```
python ../strike90/download_histdata.py ZIP_DIR --from 2009 XAUUSD XAGUSD WTIUSD USDJPY NSXUSD SPXUSD EURUSD
python audit.py ZIP_DIR results.json
python -m pytest test_kronos.py
```

Full output: `results.txt`. Data: HistData.com 1-minute bid bars. Policy rates
in `costs.py` are typed in by hand and approximate.
