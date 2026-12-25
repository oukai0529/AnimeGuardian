"""Thread-safe local state store (data/state.json) for episode dedup & archive tracking."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Optional

from anime_guardian.config import atomic_write_json

DEFAULT_STATE: dict[str, Any] = {
    "episodes": {},
    "archives": [],
    "last_sync": None,
    "last_error": None,
    "health": {},
}


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return json.loads(json.dumps(DEFAULT_STATE))
        try:
            with self.path.open("r", encoding="utf-8") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                return json.loads(json.dumps(DEFAULT_STATE))
            data = json.loads(json.dumps(DEFAULT_STATE))
            data.update(loaded)
            if not isinstance(data.get("episodes"), dict):
                data["episodes"] = {}
            if not isinstance(data.get("archives"), list):
                data["archives"] = []
            return data
        except (OSError, json.JSONDecodeError):
            return json.loads(json.dumps(DEFAULT_STATE))

    def _save_locked(self) -> None:
        atomic_write_json(self.path, self._data)

    @staticmethod
    def episode_key(subject_id: int | str, episode: int) -> str:
        return f"{subject_id}:{int(episode)}"

    def has_episode(self, subject_id: int | str, episode: int) -> bool:
        key = self.episode_key(subject_id, episode)
        with self._lock:
            ep = self._data["episodes"].get(key)
            return bool(ep and ep.get("status") in ("queued", "downloading", "downloaded", "archived"))

    def get_episode(self, subject_id: int | str, episode: int) -> Optional[dict[str, Any]]:
        key = self.episode_key(subject_id, episode)
        with self._lock:
            item = self._data["episodes"].get(key)
            return dict(item) if item else None

    def upsert_episode(
        self,
        subject_id: int | str,
        episode: int,
        **fields: Any,
    ) -> dict[str, Any]:
        key = self.episode_key(subject_id, episode)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            rec = dict(self._data["episodes"].get(key) or {})
            rec["subject_id"] = subject_id
            rec["episode"] = int(episode)
            rec.update({k: v for k, v in fields.items() if v is not None})
            rec["updated_at"] = now
            self._data["episodes"][key] = rec
            self._save_locked()
            return dict(rec)

    def list_episodes(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [dict(v) for v in self._data["episodes"].values()]
        items.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
        return items

    def add_archive_history(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._data["archives"].append(dict(entry))
            # Keep last 500 entries in history
            if len(self._data["archives"]) > 500:
                self._data["archives"] = self._data["archives"][-500:]
            self._save_locked()

    def list_archives(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in reversed(self._data["archives"][-limit:])]

    def set_last_sync(self, summary: dict[str, Any]) -> None:
        with self._lock:
            self._data["last_sync"] = summary
            self._save_locked()

    def set_last_error(self, error: Optional[str]) -> None:
        with self._lock:
            self._data["last_error"] = (
                {"message": error, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")}
                if error
                else None
            )
            self._save_locked()

    def set_health(self, health: dict[str, Any]) -> None:
        with self._lock:
            self._data["health"] = health
            self._save_locked()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))
