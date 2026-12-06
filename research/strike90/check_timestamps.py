"""Are HistData stamps fixed EST (UTC-5) or New York local time?

Three markets events happen at fixed New York clock times all year:
  * the daily trading break starts 17:00 New York
  * US jobs data (NFP) is released 08:30 New York
  * the NYSE opens 09:30 New York
If stamps were fixed EST, each would show up one hour EARLIER (16:00, 07:30,
08:30) during daylight-saving months. This prints where they actually show up.

usage: python check_timestamps.py ZIP_DIR PAIR
"""
import sys
from pathlib import Path

from data import cached_raw

df = cached_raw(Path(sys.argv[1]), sys.argv[2])
ts = df["ts"]
df["rng"] = df["h"] - df["l"]
df["hm"] = ts.dt.strftime("%H:%M")
mid = ts.dt.dayofweek.isin([1, 2, 3])
print(f"{sys.argv[2]}: {len(df):,} bars, {ts.min()} .. {ts.max()}")
print("year | summer: bars/day stamped 16h, 17h | winter: 16h, 17h | summer NFP biggest bar | "
      "summer mean 1m range 08:30 / 09:30 vs 07:30")
for year in sorted(ts.dt.year.unique()):
    y = df[ts.dt.year == year]
    yt = y["ts"]
    row = [str(year)]
    for months in ((6, 7, 8), (1, 2, 12)):
        m = y[yt.dt.month.isin(months) & mid[y.index]]
        days = max(1, m["ts"].dt.date.nunique())
        per = m.groupby(m["ts"].dt.hour).size() / days
        row.append(f"{per.get(16, 0):4.0f} {per.get(17, 0):4.0f}")
    # first Friday of June, July, August: NFP days
    stamps = []
    for mo in (6, 7, 8):
        fri = y[(yt.dt.month == mo) & (yt.dt.dayofweek == 4) & (yt.dt.day <= 7)
                & (yt.dt.hour >= 6) & (yt.dt.hour <= 11)]
        if len(fri):
            stamps.append(fri.loc[fri["rng"].idxmax(), "hm"])
    row.append(",".join(stamps))
    s = y[yt.dt.month.isin((6, 7, 8)) & (yt.dt.dayofweek < 5)]
    means = s.groupby("hm")["rng"].mean()
    row.append(f"{means.get('08:30', 0):.3g} / {means.get('09:30', 0):.3g} vs {means.get('07:30', 0):.3g}")
    print(" | ".join(row))
