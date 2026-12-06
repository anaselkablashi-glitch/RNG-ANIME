"""Reports closed trades to Skill Forge Studio by appending one JSON line per
trade to an inbox file. This bot only ever appends; the HUD only ever reads."""
from __future__ import annotations

import json
import os
from pathlib import Path


def append_trade(path: str | Path, record: dict) -> bool:
    """Append `record` unless a line with the same id is already there.
    Raises OSError when the folder is missing or the file cannot be written."""
    p = Path(path)
    prefix = ""
    if p.exists():
        text = p.read_text(encoding="utf-8")
        for line in text.splitlines():
            try:
                if json.loads(line).get("id") == record["id"]:
                    return False
            except ValueError:
                continue  # a torn line from an interrupted write
        if text and not text.endswith("\n"):
            prefix = "\n"
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(prefix + json.dumps(record, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return True
