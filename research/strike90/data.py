"""Load HistData.com ASCII M1 zips (bid quotes) into per-day session arrays."""
from __future__ import annotations

import io
import pickle
import zipfile
from pathlib import Path

import pandas as pd


def load_raw(zip_dir: Path, pair: str) -> pd.DataFrame:
    """All bars for `pair`, indexed by the timestamp exactly as HistData stamps it."""
    frames = []
    for z in sorted(zip_dir.glob(f"{pair}_*.zip")):
        with zipfile.ZipFile(z) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".csv"))
            frames.append(pd.read_csv(io.BytesIO(zf.read(name)), sep=";", header=None,
                                      names=["t", "o", "h", "l", "c", "v"], usecols=[0, 1, 2, 3, 4]))
    df = pd.concat(frames, ignore_index=True)
    df["ts"] = pd.to_datetime(df["t"], format="%Y%m%d %H%M%S")
    return df.drop(columns="t").sort_values("ts").drop_duplicates("ts").reset_index(drop=True)


def to_new_york(df: pd.DataFrame, stamps: str) -> pd.DataFrame:
    """`stamps` says how to read HistData's clock:
    "ny"  - already New York local time (follows daylight saving)
    "est" - fixed UTC-5 all year, so summer bars move forward one hour"""
    out = df.copy()
    if stamps == "est":
        out["ts"] = (out["ts"].dt.tz_localize("Etc/GMT+5").dt.tz_convert("America/New_York")
                     .dt.tz_localize(None))
    elif stamps != "ny":
        raise ValueError(stamps)
    return out


def sessions(df: pd.DataFrame, start=(9, 30), end=(16, 0)) -> dict:
    """{date: [(minute_from_0930, o, h, l, c), ...]} for bars inside the session."""
    mins = df["ts"].dt.hour * 60 + df["ts"].dt.minute
    lo, hi = start[0] * 60 + start[1], end[0] * 60 + end[1]
    d = df[(mins >= lo) & (mins <= hi)]
    m = (mins[d.index] - lo).to_numpy()
    days: dict = {}
    for date, mm, o, h, l, c in zip(d["ts"].dt.date.to_numpy(), m, d["o"].to_numpy(),
                                     d["h"].to_numpy(), d["l"].to_numpy(), d["c"].to_numpy()):
        days.setdefault(date, []).append((int(mm), float(o), float(h), float(l), float(c)))
    return days


def cached_raw(zip_dir: Path, pair: str) -> pd.DataFrame:
    cache = zip_dir / f"{pair}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    df = load_raw(zip_dir, pair)
    cache.write_bytes(pickle.dumps(df))
    return df
