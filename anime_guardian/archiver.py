"""Safe 7-Zip AES-256 archiver & AutoArchive-compatible Gist key vault."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import shutil
import string
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from anime_guardian.config import atomic_write_json, get_project_root, resolve_data_path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger("anime_guardian.archiver")

HASH_CHUNK_SIZE = 1024 * 1024  # 1 MB
_thread_lock = threading.Lock()


class GistSyncError(Exception):
    """Raised when reading/writing GitHub Gist fails (never silently wipes Gist)."""


@dataclass
class ArchiveOutcome:
    success: bool
    original_name: str = ""
    archive_name: str = ""
    archive_path: str = ""
    volumes: list[str] = field(default_factory=list)
    md5: str = ""
    sha256: str = ""
    password: str = ""
    size_bytes: int = 0
    cloud_synced: bool = False
    error: str = ""


def is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open("/proc/version", "r", encoding="utf-8") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def convert_win_path_to_local(path_str: str) -> str:
    """Convert Windows paths (e.g. D:\\Anime\\...) to WSL paths only when running in WSL."""
    if not path_str:
        return path_str
    looks_windows = len(path_str) >= 3 and path_str[1] == ":" and path_str[2] in ("\\", "/")
    if not looks_windows:
        return path_str
    if is_wsl() and shutil.which("wslpath"):
        try:
            res = subprocess.run(["wslpath", "-u", path_str], capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception as exc:
            logger.warning("wslpath 转换失败 (%s): %s", path_str, exc)
    return path_str


def generate_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def calculate_hashes(filepath: Path) -> dict[str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with filepath.open("rb") as f:
        while True:
            chunk = f.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            md5.update(chunk)
            sha256.update(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def _is_valid_record(rec: Any) -> bool:
    return isinstance(rec, dict) and bool(rec.get("md5")) and bool(rec.get("password"))


def merge_vault_records(local_records: list[Any], cloud_records: list[Any]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for source in (cloud_records, local_records):
        for rec in source:
            if not _is_valid_record(rec):
                continue
            key = (str(rec.get("md5") or "").lower(), str(rec.get("archive_name") or ""))
            if key not in merged:
                merged[key] = dict(rec)
            else:
                combined = dict(merged[key])
                for k, v in rec.items():
                    if k not in combined or combined[k] in (None, "", []):
                        combined[k] = v
                merged[key] = combined
    result = list(merged.values())
    result.sort(key=lambda r: str(r.get("created_at") or ""))
    return result


@contextmanager
def _vault_file_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _thread_lock:
        if fcntl is None:
            yield
            return
        with lock_path.open("a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _github_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.6,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "PATCH"]),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


class Archiver:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.archive_cfg = config.get("archive") or {}
        self.github_cfg = config.get("github") or {}
        self.db_path = resolve_data_path(config, "local_keys_db.json")
        self.lock_path = resolve_data_path(config, ".vault.lock")

        raw_tmp = str(self.archive_cfg.get("temp_dir") or "data/tmp_archives")
        tmp_path = Path(raw_tmp)
        self.temp_dir = tmp_path if tmp_path.is_absolute() else get_project_root() / tmp_path

    def _detect_7z(self) -> str:
        configured = str(self.archive_cfg.get("seven_zip_path") or "7z").strip()
        if configured and os.path.isfile(configured):
            return configured
        found = shutil.which(configured) or shutil.which("7z")
        return found or ""

    def load_local_keys(self) -> list[dict[str, Any]]:
        if not self.db_path.exists():
            return []
        try:
            with self.db_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def append_local_record(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        with _vault_file_lock(self.lock_path):
            current = self.load_local_keys()
            merged = merge_vault_records([record], current)
            atomic_write_json(self.db_path, merged)
            return merged

    def _gist_configured(self) -> bool:
        return bool(str(self.github_cfg.get("token") or "").strip()) and bool(
            str(self.github_cfg.get("gist_id") or "").strip()
        )

    def load_cloud_keys(self) -> list[dict[str, Any]]:
        token = str(self.github_cfg.get("token") or "").strip()
        gist_id = str(self.github_cfg.get("gist_id") or "").strip()
        filename = str(self.github_cfg.get("gist_filename") or "keys_db.json").strip()
        if not token or not gist_id:
            raise GistSyncError("未配置 github.token 或 github.gist_id。")

        url = f"https://api.github.com/gists/{gist_id}"
        headers = {
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github.v3+json",
        }
        try:
            resp = _github_session().get(url, headers=headers, timeout=15)
        except requests.RequestException as exc:
            raise GistSyncError(f"连接 GitHub Gist 失败: {exc}") from exc

        if resp.status_code != 200:
            raise GistSyncError(f"读取 Gist 失败 (HTTP {resp.status_code}): {resp.text[:160]}")

        try:
            files = resp.json().get("files") or {}
            if filename not in files:
                raise GistSyncError(f"Gist 中找不到文件 '{filename}'。")
            content = files[filename].get("content")
            if files[filename].get("truncated") and files[filename].get("raw_url"):
                raw_resp = _github_session().get(
                    files[filename]["raw_url"], headers=headers, timeout=15
                )
                if raw_resp.status_code != 200:
                    raise GistSyncError(f"读取完整 Gist 失败 (HTTP {raw_resp.status_code})")
                content = raw_resp.text
            data = json.loads(content)
            if not isinstance(data, list):
                raise GistSyncError("Gist 数据格式异常：不是 JSON 数组。")
            return data
        except GistSyncError:
            raise
        except Exception as exc:
            raise GistSyncError(f"解析 Gist 数据失败: {exc}") from exc

    def sync_record_to_gist(self, record: dict[str, Any]) -> bool:
        """Pull remote Gist safely (abort on failure!), merge record, and PATCH back."""
        token = str(self.github_cfg.get("token") or "").strip()
        gist_id = str(self.github_cfg.get("gist_id") or "").strip()
        filename = str(self.github_cfg.get("gist_filename") or "keys_db.json").strip()

        current = self.load_cloud_keys()  # Raises GistSyncError on failure -> never wipes!
        merged = merge_vault_records([record], current)

        url = f"https://api.github.com/gists/{gist_id}"
        headers = {
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github.v3+json",
        }
        payload = {
            "files": {
                filename: {
                    "content": json.dumps(merged, indent=4, ensure_ascii=False),
                }
            }
        }
        try:
            resp = _github_session().patch(url, headers=headers, json=payload, timeout=15)
        except requests.RequestException as exc:
            raise GistSyncError(f"更新 Gist 失败: {exc}") from exc

        if resp.status_code != 200:
            raise GistSyncError(f"更新 Gist 返回 HTTP {resp.status_code}: {resp.text[:160]}")
        return True

    def health_check_gist(self) -> tuple[bool, str]:
        if not self._gist_configured():
            return False, "未配置 GitHub Gist（当前将仅写入本地保险库）。"
        try:
            records = self.load_cloud_keys()
            valid = sum(1 for r in records if _is_valid_record(r))
            return True, f"GitHub Gist 连接正常（{valid} 条有效密钥）"
        except GistSyncError as exc:
            return False, str(exc)

    def archive_path(self, raw_source_path: str) -> ArchiveOutcome:
        local_path = Path(convert_win_path_to_local(raw_source_path))
        if not local_path.exists():
            return ArchiveOutcome(success=False, error=f"找不到源文件/目录: {local_path}")

        seven_zip = self._detect_7z()
        if not seven_zip:
            return ArchiveOutcome(success=False, error="未找到 7z 可执行文件，请安装 p7zip-full。")

        self.temp_dir.mkdir(parents=True, exist_ok=True)
        original_name = local_path.name
        base_name = f"archive_{int(time.time())}_{secrets.token_hex(3)}.7z"
        base_path = self.temp_dir / base_name

        password = generate_password()
        level = int(self.archive_cfg.get("compression_level", 0))
        split_size = str(self.archive_cfg.get("split_size") or "").strip().lower()

        cmd = [
            seven_zip,
            "a",
            str(base_path),
            str(local_path),
            f"-p{password}",
            "-mhe=on",
            f"-mx={level}",
        ]
        if split_size:
            cmd.append(f"-v{split_size}")

        logger.info("正在加密归档: %s (mx=%s, split=%s)", original_name, level, split_size or "off")
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        except Exception as exc:
            return ArchiveOutcome(success=False, original_name=original_name, error=str(exc))

        if res.returncode != 0:
            return ArchiveOutcome(
                success=False,
                original_name=original_name,
                error=(res.stderr or res.stdout or "").strip()[:300],
            )

        volumes: list[Path] = []
        if base_path.exists():
            primary = base_path
            volumes = [base_path]
        else:
            prefix = base_path.name + "."
            volumes = sorted(
                p for p in self.temp_dir.iterdir()
                if p.is_file() and p.name.startswith(prefix) and p.name[len(prefix):].isdigit()
            )
            if not volumes:
                return ArchiveOutcome(
                    success=False,
                    original_name=original_name,
                    error="7z 完成但未找到输出文件。",
                )
            primary = volumes[0]

        total_size = sum(v.stat().st_size for v in volumes)
        hashes = calculate_hashes(primary)

        record = {
            "original_name": original_name,
            "archive_name": primary.name,
            "md5": hashes["md5"],
            "sha256": hashes["sha256"],
            "password": password,
            "size_bytes": total_size,
            "is_split": len(volumes) > 1,
            "volumes": [v.name for v in volumes],
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

        # Persist locally FIRST so keys are never lost
        self.append_local_record(record)

        cloud_synced = False
        if self._gist_configured():
            try:
                cloud_synced = self.sync_record_to_gist(record)
                logger.info("密钥已同步至 GitHub Gist: %s", primary.name)
            except GistSyncError as exc:
                logger.warning("云端密钥同步失败（已安全保存在本地）: %s", exc)
        else:
            logger.info("未配置 Gist，密钥已仅保存至本地保险库。")

        return ArchiveOutcome(
            success=True,
            original_name=original_name,
            archive_name=primary.name,
            archive_path=str(primary),
            volumes=[str(v) for v in volumes],
            md5=hashes["md5"],
            sha256=hashes["sha256"],
            password=password,
            size_bytes=total_size,
            cloud_synced=cloud_synced,
        )
