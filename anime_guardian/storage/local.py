"""Local filesystem storage backend (Windows D: / NAS mount / Docker volume)."""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import Any

from anime_guardian.archiver import convert_win_path_to_local
from anime_guardian.storage.base import StorageBackend, StorageError

logger = logging.getLogger("anime_guardian.storage.local")


class LocalStorageBackend(StorageBackend):
    name = "local"

    def __init__(self, cfg: dict[str, Any]) -> None:
        raw = str(cfg.get("target_dir") or "/mnt/d/Anime_Archive").strip()
        self.raw_target = raw
        self.target_dir = Path(convert_win_path_to_local(raw))

    def health_check(self) -> tuple[bool, str]:
        try:
            self.target_dir.mkdir(parents=True, exist_ok=True)
            if not os.access(self.target_dir, os.W_OK):
                return False, f"本地归档目录不可写: {self.target_dir}"
            return True, f"本地归档目录就绪: {self.target_dir}"
        except OSError as exc:
            return False, f"无法访问本地归档目录 ({self.target_dir}): {exc}"

    def upload(self, local_file: Path, archive_name: str) -> str:
        if not local_file.exists():
            raise StorageError(f"本地待归档文件不存在: {local_file}")
        try:
            self.target_dir.mkdir(parents=True, exist_ok=True)
            dest = self.target_dir / archive_name
            shutil.copy2(str(local_file), str(dest))
            if dest.stat().st_size != local_file.stat().st_size:
                raise StorageError(f"文件拷贝校验失败: {dest}")
            logger.info("已归档至本地目录: %s", dest)
            return str(dest)
        except OSError as exc:
            raise StorageError(f"本地归档失败: {exc}") from exc

    def exists(self, archive_name: str) -> bool:
        return (self.target_dir / archive_name).is_file()
