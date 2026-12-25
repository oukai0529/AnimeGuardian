"""qBittorrent WebUI API wrapper with dedup, progress monitoring, and file filtering."""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

import qbittorrentapi

from anime_guardian.matcher import extract_episode_number

logger = logging.getLogger("anime_guardian.downloader")


class QBittorrentClient:
    def __init__(self, config: dict[str, Any]) -> None:
        self.cfg = config.get("qbittorrent") or {}
        self.category = str(self.cfg.get("category") or "AnimeGuardian")
        self.exclude_exts = [
            str(ext).lower() for ext in (self.cfg.get("exclude_file_extensions") or [])
        ]
        self._client: Optional[qbittorrentapi.Client] = None

    def _connect(self) -> qbittorrentapi.Client:
        if self._client is None:
            self._client = qbittorrentapi.Client(
                host=str(self.cfg.get("host") or "localhost"),
                port=int(self.cfg.get("port") or 8080),
                username=str(self.cfg.get("username") or "admin"),
                password=str(self.cfg.get("password") or ""),
                REQUESTS_ARGS={"timeout": (5, 15)},
            )
            self._client.auth_log_in()
        return self._client

    def health_check(self) -> tuple[bool, str]:
        try:
            client = self._connect()
            ver = client.app.version
            return True, f"qBittorrent 已连接 (v{ver})"
        except Exception as exc:
            self._client = None
            return False, f"qBittorrent 连接失败: {exc}"

    def list_torrents(self, category_only: bool = True) -> list[dict[str, Any]]:
        client = self._connect()
        kwargs: dict[str, Any] = {}
        if category_only and self.category:
            kwargs["category"] = self.category
        torrents = client.torrents_info(**kwargs)
        items: list[dict[str, Any]] = []
        for t in torrents:
            items.append(
                {
                    "hash": getattr(t, "hash", ""),
                    "name": getattr(t, "name", ""),
                    "state": getattr(t, "state", ""),
                    "progress": round(float(getattr(t, "progress", 0.0)) * 100, 1),
                    "dlspeed": int(getattr(t, "dlspeed", 0) or 0),
                    "upspeed": int(getattr(t, "upspeed", 0) or 0),
                    "size": int(getattr(t, "size", 0) or 0),
                    "eta": int(getattr(t, "eta", 0) or 0),
                    "content_path": str(getattr(t, "content_path", "") or ""),
                    "tags": str(getattr(t, "tags", "") or ""),
                }
            )
        return items

    def has_existing_episode(self, anime_title: str, episode: int) -> bool:
        """Check whether qBittorrent already contains a torrent for this anime & episode."""
        try:
            torrents = self.list_torrents(category_only=False)
        except Exception:
            return False

        title_low = anime_title.lower().strip()
        for t in torrents:
            name_low = t["name"].lower()
            tags_low = t["tags"].lower()
            if title_low and (title_low in name_low or title_low in tags_low):
                ep = extract_episode_number(t["name"])
                if ep == episode:
                    return True
        return False

    def add_torrent_bytes(
        self,
        torrent_bytes: bytes,
        save_path: str,
        tags: list[str],
    ) -> Optional[str]:
        client = self._connect()
        # Ensure category exists (ignore if already present)
        if self.category:
            try:
                client.torrents_create_category(name=self.category)
            except Exception:
                pass

        before_hashes = {t.hash for t in client.torrents_info(category=self.category or None)}
        res = client.torrents_add(
            torrent_files=torrent_bytes,
            save_path=save_path or None,
            category=self.category or None,
            tags=",".join(tags),
        )
        if str(res).lower().startswith("fail"):
            raise RuntimeError(f"qBittorrent 拒绝添加种子: {res}")

        # Try to locate newly added torrent hash for file filtering
        new_hash: Optional[str] = None
        if self.exclude_exts:
            time.sleep(0.8)
            for t in client.torrents_info(category=self.category or None):
                if t.hash not in before_hashes:
                    new_hash = t.hash
                    self._apply_file_filters(client, t.hash)
                    break
        else:
            for t in client.torrents_info(category=self.category or None):
                if t.hash not in before_hashes:
                    new_hash = t.hash
                    break
        return new_hash

    def _apply_file_filters(self, client: qbittorrentapi.Client, torrent_hash: str) -> None:
        if not self.exclude_exts:
            return
        try:
            files = client.torrents_files(torrent_hash=torrent_hash)
            skip_ids = [
                f.id
                for f in files
                if any(str(f.name).lower().endswith(ext) for ext in self.exclude_exts)
            ]
            if skip_ids:
                client.torrents_file_priority(
                    torrent_hash=torrent_hash, file_ids=skip_ids, priority=0
                )
                logger.info("已过滤 %d 个无关文件 (%s)", len(skip_ids), torrent_hash[:8])
        except Exception as exc:
            logger.debug("文件过滤跳过 (%s): %s", torrent_hash[:8], exc)
