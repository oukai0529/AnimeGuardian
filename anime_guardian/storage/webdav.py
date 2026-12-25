"""Universal WebDAV cold storage backend (Alist, Nextcloud, InfiniCLOUD, Jianguoyun, NAS)."""

from __future__ import annotations

import logging
import posixpath
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from anime_guardian.storage.base import StorageBackend, StorageError

logger = logging.getLogger("anime_guardian.storage.webdav")


class WebDAVStorageBackend(StorageBackend):
    name = "webdav"

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.base_url = str(cfg.get("url") or "").strip().rstrip("/")
        self.username = str(cfg.get("username") or "").strip()
        self.password = str(cfg.get("password") or "")
        self.remote_dir = "/" + str(cfg.get("remote_dir") or "/AnimeGuardian").strip("/")

    def _auth(self) -> tuple[str, str] | None:
        if self.username or self.password:
            return (self.username, self.password)
        return None

    def _build_url(self, remote_path: str) -> str:
        clean = "/" + remote_path.strip("/")
        encoded = "/".join(quote(part, safe="") for part in clean.split("/"))
        return f"{self.base_url}{encoded}"

    def _ensure_remote_dir(self) -> None:
        if self.remote_dir == "/":
            return
        parts = [p for p in self.remote_dir.split("/") if p]
        current = ""
        for part in parts:
            current = posixpath.join(current, part)
            url = self._build_url(current) + "/"
            resp = requests.request("MKCOL", url, auth=self._auth(), timeout=15)
            # 201 Created, 405 Method Not Allowed (already exists), 301/302/409
            if resp.status_code not in (200, 201, 204, 301, 302, 405):
                # Some WebDAV servers return 409/403 when parent already exists; verify via PROPFIND
                check = requests.request(
                    "PROPFIND", url, auth=self._auth(), headers={"Depth": "0"}, timeout=15
                )
                if check.status_code not in (200, 207):
                    raise StorageError(
                        f"WebDAV 创建目录失败 ({url}): HTTP {resp.status_code}"
                    )

    def health_check(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "WebDAV 未配置 url。"
        try:
            resp = requests.request(
                "PROPFIND",
                self._build_url(self.remote_dir) + "/",
                auth=self._auth(),
                headers={"Depth": "0"},
                timeout=12,
            )
            if resp.status_code in (200, 207):
                return True, f"WebDAV 连接正常 ({self.remote_dir})"
            if resp.status_code == 404:
                root_resp = requests.request(
                    "PROPFIND",
                    self.base_url + "/",
                    auth=self._auth(),
                    headers={"Depth": "0"},
                    timeout=12,
                )
                if root_resp.status_code in (200, 207):
                    return True, f"WebDAV 连通（上传时将自动创建 {self.remote_dir}）"
            if resp.status_code in (401, 403):
                return False, f"WebDAV 认证失败 (HTTP {resp.status_code})，请检查用户名或应用密码。"
            return False, f"WebDAV 返回异常状态: HTTP {resp.status_code}"
        except requests.RequestException as exc:
            return False, f"WebDAV 连接失败: {exc}"

    def upload(self, local_file: Path, archive_name: str) -> str:
        if not self.base_url:
            raise StorageError("WebDAV 未配置 url。")
        if not local_file.exists():
            raise StorageError(f"待上传文件不存在: {local_file}")

        expected_size = local_file.stat().st_size
        self._ensure_remote_dir()
        remote_path = posixpath.join(self.remote_dir, archive_name)
        url = self._build_url(remote_path)

        try:
            with local_file.open("rb") as f:
                put_resp = requests.put(
                    url,
                    data=f,
                    auth=self._auth(),
                    headers={"Content-Type": "application/octet-stream"},
                    timeout=(15, 600),
                )
            if put_resp.status_code not in (200, 201, 204):
                raise StorageError(f"WebDAV PUT 失败 (HTTP {put_resp.status_code}): {put_resp.text[:200]}")

            # Verify upload via HEAD Content-Length when available
            head_resp = requests.head(url, auth=self._auth(), timeout=15)
            if head_resp.status_code == 200:
                cl = head_resp.headers.get("Content-Length")
                if cl is not None and cl.isdigit() and int(cl) != expected_size:
                    raise StorageError(
                        f"WebDAV 上传校验大小不一致: 本地 {expected_size} vs 远端 {cl}"
                    )
            logger.info("WebDAV 上传并校验成功: %s", remote_path)
            return f"webdav:{remote_path}"
        except requests.RequestException as exc:
            raise StorageError(f"WebDAV 上传失败: {exc}") from exc

    def exists(self, archive_name: str) -> bool:
        if not self.base_url:
            return False
        remote_path = posixpath.join(self.remote_dir, archive_name)
        url = self._build_url(remote_path)
        try:
            resp = requests.head(url, auth=self._auth(), timeout=12)
            return resp.status_code == 200
        except requests.RequestException:
            return False
