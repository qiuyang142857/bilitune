"""SQLite 任务记录：歌单、每首歌的状态，用于历史与中断恢复。线程安全（单连接 + 锁）。"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from bilitune import paths

# 状态流转：pending →(选择) chosen →(下载) downloading → done / failed；pending → skipped；
# 用户从列表删除 → removed（未下载的才可删；重新导入同一歌单时保持删除）
STATES = ("pending", "chosen", "downloading", "done", "failed", "skipped", "removed")
REMOVABLE = ("pending", "chosen", "failed", "skipped")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    raw TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending',
    video_url TEXT,
    video_title TEXT,
    file TEXT,
    error TEXT,
    updated REAL NOT NULL,
    UNIQUE (playlist_id, position)
);
"""


@dataclass(frozen=True)
class Item:
    id: int
    position: int
    raw: str
    state: str
    video_url: str | None
    video_title: str | None
    file: str | None
    error: str | None


class Store:
    def __init__(self, db_path: Path | None = None):
        self.path = db_path or (paths.data_dir() / "bilitune.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- 歌单 ----
    def open_playlist(self, source: str, name: str, raws: list[str]) -> int:
        """创建或打开歌单，并与当前内容对齐：位置相同且文本相同的条目保留状态，其余重置。"""
        now = time.time()
        with self._lock, self._db:
            row = self._db.execute("SELECT id FROM playlists WHERE source = ?", (source,)).fetchone()
            if row:
                pid = row["id"]
                self._db.execute("UPDATE playlists SET name = ?, updated = ? WHERE id = ?", (name, now, pid))
            else:
                pid = self._db.execute(
                    "INSERT INTO playlists (source, name, created, updated) VALUES (?, ?, ?, ?)", (source, name, now, now)
                ).lastrowid
            existing = {r["position"]: r["raw"] for r in self._db.execute(
                "SELECT position, raw FROM items WHERE playlist_id = ?", (pid,))}
            for pos, raw in enumerate(raws):
                if existing.get(pos) == raw:
                    continue
                self._db.execute(
                    "INSERT INTO items (playlist_id, position, raw, state, updated) VALUES (?, ?, ?, 'pending', ?) "
                    "ON CONFLICT (playlist_id, position) DO UPDATE SET raw = excluded.raw, state = 'pending', "
                    "video_url = NULL, video_title = NULL, file = NULL, error = NULL, updated = excluded.updated",
                    (pid, pos, raw, now),
                )
            self._db.execute("DELETE FROM items WHERE playlist_id = ? AND position >= ?", (pid, len(raws)))
            # 上次中断时正在下载的，恢复为“已选择”，重新下载
            self._db.execute(
                "UPDATE items SET state = 'chosen' WHERE playlist_id = ? AND state = 'downloading'", (pid,))
        return pid

    def items(self, playlist_id: int) -> list[Item]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, position, raw, state, video_url, video_title, file, error FROM items "
                "WHERE playlist_id = ? ORDER BY position", (playlist_id,)).fetchall()
        return [Item(**dict(r)) for r in rows]

    def update(self, item_id: int, state: str, **fields) -> None:
        if state not in STATES:
            raise ValueError(state)
        allowed = {"video_url", "video_title", "file", "error"}
        bad = set(fields) - allowed
        if bad:
            raise ValueError(bad)
        cols = ", ".join(f"{k} = ?" for k in fields)
        sql = f"UPDATE items SET state = ?, updated = ?{', ' + cols if cols else ''} WHERE id = ?"
        with self._lock, self._db:
            self._db.execute(sql, (state, time.time(), *fields.values(), item_id))

    def get(self, item_id: int) -> Item | None:
        with self._lock:
            r = self._db.execute(
                "SELECT id, position, raw, state, video_url, video_title, file, error FROM items WHERE id = ?", (item_id,)
            ).fetchone()
        return Item(**dict(r)) if r else None

    def remove(self, item_id: int) -> bool:
        """把未下载的条目标记为已删除。正在下载或已完成的不能删，返回 False。"""
        with self._lock, self._db:
            cur = self._db.execute(
                f"UPDATE items SET state = 'removed', updated = ? WHERE id = ? AND state IN ({','.join('?' * len(REMOVABLE))})",
                (time.time(), item_id, *REMOVABLE),
            )
            return cur.rowcount == 1

    def reset_failed(self, playlist_id: int) -> int:
        with self._lock, self._db:
            return self._db.execute(
                "UPDATE items SET state = CASE WHEN video_url IS NULL THEN 'pending' ELSE 'chosen' END, error = NULL "
                "WHERE playlist_id = ? AND state IN ('failed', 'skipped')", (playlist_id,)).rowcount

    def history(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT p.id, p.name, p.source, p.updated, SUM(i.state != 'removed') AS total, "
                "SUM(i.state = 'done') AS done, SUM(i.state = 'failed') AS failed, SUM(i.state = 'skipped') AS skipped "
                "FROM playlists p LEFT JOIN items i ON i.playlist_id = p.id GROUP BY p.id ORDER BY p.updated DESC LIMIT ?",
                (limit,)).fetchall()
        return [dict(r) for r in rows]
