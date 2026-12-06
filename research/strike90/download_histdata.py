"""Download HistData.com free ASCII M1 bars by submitting the site's own
download form, one file at a time.

usage: python download_histdata.py OUT_DIR [--from YEAR] XAUUSD EURUSD ...
Years from YEAR (default 2016) to 2025 come as one zip each; 2026 comes month by month.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

BASE = "https://www.histdata.com"
PAGE = BASE + "/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/{pair}/{period}"


def curl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["curl", "-sS", "-m", "180", *args], capture_output=True)


def fetch(pair: str, period: str, out: Path) -> str:
    if out.exists() and out.stat().st_size > 1000:
        return "cached"
    url = PAGE.format(pair=pair.lower(), period=period)
    page = curl(url).stdout.decode("utf-8", "ignore")
    form = page[page.find('id="file_down"'):]
    fields = dict(re.findall(r'name="(\w+)" id="\w+" value="([^"]*)"', form[: form.find("</form>")]))
    if "tk" not in fields:
        return "no form (period not published)"
    args = [x for k, v in fields.items() for x in ("--data-urlencode", f"{k}={v}")]
    res = curl("-e", url, *args, "-o", str(out), "-w", "%{http_code}", BASE + "/get.php")
    if not out.exists() or out.read_bytes()[:2] != b"PK":
        out.unlink(missing_ok=True)
        return f"failed ({res.stdout.decode()})"
    return f"ok {out.stat().st_size // 1024} KB"


def main() -> None:
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    args = sys.argv[2:]
    first = 2016
    if args[0] == "--from":
        first, args = int(args[1]), args[2:]
    for pair in args:
        periods = [str(y) for y in range(first, 2026)] + [f"2026/{m}" for m in range(1, 13)]
        for period in periods:
            name = f"{pair}_{period.replace('/', '_')}.zip"
            status = fetch(pair, period, out_dir / name)
            print(f"{name:26} {status}", flush=True)
            if status != "cached":
                time.sleep(1.5)


if __name__ == "__main__":
    main()
