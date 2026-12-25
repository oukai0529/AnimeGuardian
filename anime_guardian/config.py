"""Unified configuration loader, atomic writer, redaction, and patch merging."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

MASK = "••••••••"

DEFAULT_CONFIG: dict[str, Any] = {
    "bangumi": {
        "app_id": "",
        "app_secret": "",
        "access_token": "",
        "refresh_token": "",
        "base_url": "https://api.bgm.tv",
        "oauth_url": "https://bgm.tv",
        "oauth_fallback_url": "https://chii.in",
    },
    "tracker": {
        "provider": "bangumi",
        "local_watchlist": [],
    },
    "deepseek": {
        "enabled": True,
        "api_key": "",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
    },
    "qbittorrent": {
        "host": "localhost",
        "port": 8080,
        "username": "admin",
        "password": "",
        "category": "AnimeGuardian",
        "exclude_file_extensions": [".txt", ".html", ".url", ".nfo"],
    },
    "preferences": {
        "subgroup_priority": [
            "LoliHouse",
            "桜都字幕组",
            "北宇治字幕组",
            "喵萌奶茶屋",
            "ANi",
            "SweetSub",
        ],
        "resolution_priority": ["1080p", "2160p", "4K", "720p"],
        "language_priority": ["简日", "简体", "CHS", "GB", "繁日"],
        "exclude_keywords": ["合集", "全集", "01-12", "01-24", "招募", "BDRip"],
        "remote_preferences_url": "",
    },
    "rss": {
        "mikan_base_url": "https://mikanani.me",
        "custom_feeds": [],
    },
    "archive": {
        "enabled": True,
        "mode": "on_download",  # "on_download" | "on_watched" | "both"
        "seven_zip_path": "7z",
        "compression_level": 0,
        "split_size": "",
        "temp_dir": "data/tmp_archives",
        "delete_archive_after_upload": True,
        "delete_original": False,
        "cleanup_original_after_days": 0,
    },
    "github": {
        "token": "",
        "gist_id": "",
        "gist_filename": "keys_db.json",
    },
    "storage": {
        "backend": "local",  # "local" | "webdav" | "rclone"
        "local": {
            "target_dir": "/mnt/d/Anime_Archive",
        },
        "webdav": {
            "url": "",
            "username": "",
            "password": "",
            "remote_dir": "/AnimeGuardian",
        },
        "rclone": {
            "binary": "rclone",
            "remote": "",
            "extra_args": [],
        },
    },
    "paths": {
        "download_dir": "",
        "data_dir": "data",
    },
    "scheduler": {
        "interval_minutes": 30,
        "auto_start": True,
    },
    "web": {
        "host": "0.0.0.0",
        "port": 8765,
    },
    "notifications": {
        "wsl_toast": False,
        "webhook_url": "",
    },
}

# Paths to sensitive values redacted before sending over the Web API
SECRET_PATHS: tuple[tuple[str, ...], ...] = (
    ("bangumi", "app_secret"),
    ("bangumi", "access_token"),
    ("bangumi", "refresh_token"),
    ("deepseek", "api_key"),
    ("qbittorrent", "password"),
    ("github", "token"),
    ("storage", "webdav", "password"),
    ("notifications", "webhook_url"),
)


def get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_config_path(config_path: Optional[str | os.PathLike[str]] = None) -> Path:
    if config_path is not None:
        return Path(config_path)
    env_path = os.environ.get("AG_CONFIG_PATH")
    if env_path:
        return Path(env_path)
    return get_project_root() / "config.json"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass
        raise


def load_config(config_path: Optional[str | os.PathLike[str]] = None) -> dict[str, Any]:
    path = get_config_path(config_path)
    loaded: dict[str, Any] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
            if isinstance(raw, dict):
                loaded = raw
    cfg = _deep_merge(DEFAULT_CONFIG, loaded)

    # Environment variable overrides
    if os.environ.get("AG_WEB_PORT"):
        try:
            cfg["web"]["port"] = int(os.environ["AG_WEB_PORT"])
        except ValueError:
            pass
    if os.environ.get("AG_WEB_HOST"):
        cfg["web"]["host"] = os.environ["AG_WEB_HOST"]
    if os.environ.get("AG_DATA_DIR"):
        cfg["paths"]["data_dir"] = os.environ["AG_DATA_DIR"]
    if os.environ.get("AG_DOWNLOAD_DIR"):
        cfg["paths"]["download_dir"] = os.environ["AG_DOWNLOAD_DIR"]
    if os.environ.get("AG_DEEPSEEK_API_KEY"):
        cfg["deepseek"]["api_key"] = os.environ["AG_DEEPSEEK_API_KEY"]
    if os.environ.get("AG_GITHUB_TOKEN"):
        cfg["github"]["token"] = os.environ["AG_GITHUB_TOKEN"]
    if os.environ.get("AG_GITHUB_GIST_ID"):
        cfg["github"]["gist_id"] = os.environ["AG_GITHUB_GIST_ID"]

    return cfg


def save_config(
    config: dict[str, Any],
    config_path: Optional[str | os.PathLike[str]] = None,
) -> Path:
    path = get_config_path(config_path)
    merged = _deep_merge(DEFAULT_CONFIG, config)
    atomic_write_json(path, merged)
    return path


def resolve_data_path(config: dict[str, Any], filename: str = "") -> Path:
    raw = str(config.get("paths", {}).get("data_dir") or "data")
    base = Path(raw)
    if not base.is_absolute():
        base = get_project_root() / base
    base.mkdir(parents=True, exist_ok=True)
    return base / filename if filename else base


def redact_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy with all secret fields masked if non-empty."""
    redacted = copy.deepcopy(config)
    for path in SECRET_PATHS:
        node = redacted
        for part in path[:-1]:
            if not isinstance(node, dict) or part not in node:
                node = None
                break
            node = node[part]
        if isinstance(node, dict) and path[-1] in node:
            val = node[path[-1]]
            node[path[-1]] = MASK if val else ""
    return redacted


def merge_config_update(current: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Merge a Web UI config update into current, preserving secrets sent as MASK."""
    updated = copy.deepcopy(current)

    def _apply(dst: dict[str, Any], src: dict[str, Any], prefix: tuple[str, ...]) -> None:
        for k, v in src.items():
            full_path = prefix + (k,)
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                _apply(dst[k], v, full_path)
            else:
                if full_path in SECRET_PATHS and v == MASK:
                    continue
                dst[k] = copy.deepcopy(v)

    _apply(updated, patch, ())
    return _deep_merge(DEFAULT_CONFIG, updated)
