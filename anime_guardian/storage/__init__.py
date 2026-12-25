"""Pluggable cold storage backends (Local / WebDAV / rclone)."""

from __future__ import annotations

from typing import Any

from anime_guardian.storage.base import StorageBackend
from anime_guardian.storage.local import LocalStorageBackend
from anime_guardian.storage.rclone import RcloneStorageBackend
from anime_guardian.storage.webdav import WebDAVStorageBackend


def create_storage_backend(config: dict[str, Any]) -> StorageBackend:
    storage_cfg = config.get("storage") or {}
    backend = str(storage_cfg.get("backend") or "local").strip().lower()
    if backend == "webdav":
        return WebDAVStorageBackend(storage_cfg.get("webdav") or {})
    if backend == "rclone":
        return RcloneStorageBackend(storage_cfg.get("rclone") or {})
    return LocalStorageBackend(storage_cfg.get("local") or {})


__all__ = [
    "StorageBackend",
    "LocalStorageBackend",
    "WebDAVStorageBackend",
    "RcloneStorageBackend",
    "create_storage_backend",
]
