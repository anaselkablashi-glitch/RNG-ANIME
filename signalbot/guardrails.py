"""Hard limits shared by every bot in the demo arena. They are code, not
settings: config.toml can make the bot stricter than these, never looser."""
from __future__ import annotations

from pathlib import Path

DEMO_ONLY = True
MAX_RISK_PCT = 1.0  # of account balance, per signal
DAILY_LOSS_PCT = 3.0  # of the day's starting balance; kill-switch

_SYNCED = ("google drive", "googledrive", "my drive", "cloudstorage", "onedrive", "dropbox", "icloud")


def assert_local_folder(folder: Path) -> None:
    """The bot's folder holds the Telegram login and keys, so it must not be
    inside a cloud-synced folder."""
    where = str(folder.resolve()).lower()
    if any(mark in where for mark in _SYNCED):
        raise SystemExit(
            f"The bot is in a cloud-synced folder ({folder.resolve()}). Its Telegram login would be "
            "uploaded. Move the bot folder somewhere local, such as C:\\signalbot, and run it again."
        )
