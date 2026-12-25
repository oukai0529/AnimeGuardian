"""Universal rclone cold storage backend (Google Drive, OneDrive, S3, R2, Alist, WebDAV, etc.)."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

from anime_guardian.storage.base import StorageBackend, StorageError

logger = logging.getLogger("anime_guardian.storage.rclone")


class RcloneStorageBackend(StorageBackend):
    name = "rclone"

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.binary = str(cfg.get("binary") or "rclone").strip() or "rclone"
        self.remote = str(cfg.get("remote") or "").strip().rstrip("/")
        self.extra_args = [str(a) for a in (cfg.get("extra_args") or [])]

    def _remote_file(self, archive_name: str) -> str:
        return f"{self.remote}/{archive_name}" if self.remote else archive_name

    def health_check(self) -> tuple[bool, str]:
        if not shutil.which(self.binary):
            return False, f"未找到 rclone 可执行文件: {self.binary}"
        if not self.remote:
            return False, "未配置 storage.rclone.remote（例如 gdrive:AnimeGuardian 或 s3:mybucket/anime）。"
        try:
            res = subprocess.run(
                [self.binary, "lsd", self.remote, *self.extra_args],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if res.returncode == 0:
                return True, f"rclone 远端就绪: {self.remote}"
            return False, f"rclone 检查失败: {(res.stderr or res.stdout).strip()[:200]}"
        except Exception as exc:
            return False, f"rclone 执行异常: {exc}"

    def upload(self, local_file: Path, archive_name: str) -> str:
        if not shutil.which(self.binary):
            raise StorageError(f"未找到 rclone 可执行文件: {self.binary}")
        if not self.remote:
            raise StorageError("未配置 storage.rclone.remote。")
        if not local_file.exists():
            raise StorageError(f"待上传文件不存在: {local_file}")

        dest = self._remote_file(archive_name)
        expected_size = local_file.stat().st_size
        cmd = [self.binary, "copyto", str(local_file), dest, *self.extra_args]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
            if res.returncode != 0:
                raise StorageError(
                    f"rclone copyto 失败: {(res.stderr or res.stdout).strip()[:300]}"
                )
            # Verify via lsjson
            verify = subprocess.run(
                [self.binary, "lsjson", dest, *self.extra_args],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if verify.returncode == 0 and verify.stdout.strip():
                items = json.loads(verify.stdout)
                if isinstance(items, list) and items:
                    remote_size = int(items[0].get("Size", expected_size))
                    if remote_size != expected_size:
                        raise StorageError(
                            f"rclone 远端校验大小不一致: 本地 {expected_size} vs 远端 {remote_size}"
                        )
            logger.info("rclone 上传成功: %s", dest)
            return f"rclone:{dest}"
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(f"rclone 上传异常: {exc}") from exc

    def exists(self, archive_name: str) -> bool:
        if not shutil.which(self.binary) or not self.remote:
            return False
        dest = self._remote_file(archive_name)
        try:
            res = subprocess.run(
                [self.binary, "lsjson", dest, *self.extra_args],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if res.returncode != 0 or not res.stdout.strip():
                return False
            items = json.loads(res.stdout)
            return isinstance(items, list) and len(items) > 0
        except Exception:
            return False
