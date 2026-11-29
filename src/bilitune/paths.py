"""默认目录。仅 macOS 已实测，Windows / Linux 按各自惯例推断。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "BiliTune"


def default_download_dir() -> Path:
    return Path.home() / "Music" / APP_NAME


def data_dir() -> Path:
    """存放历史数据库等内部文件的目录。"""
    override = os.environ.get("BILITUNE_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return Path(base) / APP_NAME if base else Path.home() / APP_NAME
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "bilitune"
