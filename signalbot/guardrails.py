"""Safety checks that are code, not settings. The trading rules themselves
(risk per signal, daily and overall loss stops, hold time) live in config.toml."""
from __future__ import annotations

from pathlib import Path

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
