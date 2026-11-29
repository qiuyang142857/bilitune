"""用户设置（JSON，存于数据目录）。只保存“从哪里读取登录信息”，从不保存 Cookie 内容本身。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from bilitune import paths

SUPPORTED_BROWSERS = ("chrome", "edge", "safari", "firefox", "brave", "chromium", "opera", "vivaldi")


@dataclass
class Settings:
    cookies_browser: str | None = None  # 例如 "chrome"，交给 yt-dlp --cookies-from-browser
    cookies_file: str | None = None     # Netscape 格式 cookies.txt 路径
    download_dir: str | None = None     # 默认下载目录（None = ~/Music/BiliTune）
    audio_format: str | None = None     # 默认格式（None = mp3）

    @property
    def login_configured(self) -> bool:
        return bool(self.cookies_browser or self.cookies_file)


def settings_path() -> Path:
    return paths.data_dir() / "settings.json"


def load() -> Settings:
    p = settings_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    known = {k: data.get(k) for k in Settings.__dataclass_fields__}
    return Settings(**{k: v if isinstance(v, str) and v else None for k, v in known.items()})


def save(s: Settings) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
