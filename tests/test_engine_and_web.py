"""Tests for engine TTL safety, dedup, and FastAPI Web dashboard endpoints."""

import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from anime_guardian.config import MASK
from anime_guardian.engine import AnimeGuardianEngine
from anime_guardian.web.server import create_app


def _make_engine(tmp_path: Path) -> AnimeGuardianEngine:
    cfg_path = tmp_path / "config.json"
    cfg = {
        "paths": {"data_dir": str(tmp_path / "data"), "download_dir": str(tmp_path / "dl")},
        "archive": {
            "enabled": True,
            "mode": "on_watched",
            "temp_dir": str(tmp_path / "tmp"),
            "cleanup_original_after_days": 30,
        },
        "storage": {"backend": "local", "local": {"target_dir": str(tmp_path / "cold")}},
        "bangumi": {"access_token": "secret_token"},
        "deepseek": {"enabled": False, "api_key": "sk-secret"},
        "github": {"token": "ghp_secret", "gist_id": "gid"},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    return AnimeGuardianEngine(config_path=cfg_path)


def test_ttl_cleanup_refuses_delete_if_remote_missing(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)
    original = tmp_path / "old_video.mp4"
    original.write_bytes(b"precious-video")

    old_ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 60 * 86400))
    engine.state.upsert_episode(
        101,
        1,
        title="TestAnime",
        status="archived",
        local_path=str(original),
        archive_name="missing_remote.7z",
        archived_at=old_ts,
    )

    res = engine.cleanup_expired_originals()
    assert res["deleted"] == 0
    assert original.exists()  # MUST survive when remote backup is missing!

    # Now place the verified remote archive
    remote_arc = tmp_path / "cold" / "missing_remote.7z"
    remote_arc.parent.mkdir(parents=True, exist_ok=True)
    remote_arc.write_bytes(b"backup")

    res2 = engine.cleanup_expired_originals()
    assert res2["deleted"] == 1
    assert not original.exists()


def test_web_dashboard_endpoints_and_redaction(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)
    app = create_app(engine)
    client = TestClient(app)

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "AnimeGuardian" in r_home.text

    r_status = client.get("/api/status")
    assert r_status.status_code == 200
    assert r_status.json()["version"] == "2.0.0"

    r_cfg = client.get("/api/config")
    assert r_cfg.status_code == 200
    assert r_cfg.json()["bangumi"]["access_token"] == MASK
    assert r_cfg.json()["github"]["token"] == MASK
    assert r_cfg.json()["deepseek"]["api_key"] == MASK

    r_logs = client.get("/api/logs")
    assert r_logs.status_code == 200
    assert isinstance(r_logs.json()["logs"], list)

    r_vault = client.get("/api/vault")
    assert r_vault.status_code == 200
    assert r_vault.json()["count"] == 0
