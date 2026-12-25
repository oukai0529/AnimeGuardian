"""FastAPI server exposing status, logs, key vault, redacted settings, and manual actions."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from anime_guardian.config import redact_config
from anime_guardian.engine import AnimeGuardianEngine
from anime_guardian.logging_utils import get_ring_handler

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ArchivePathRequest(BaseModel):
    path: str


def create_app(engine: AnimeGuardianEngine) -> FastAPI:
    app = FastAPI(title="AnimeGuardian Dashboard", version="2.0.0")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/status")
    def get_status() -> JSONResponse:
        return JSONResponse(engine.get_dashboard_status())

    @app.get("/api/logs")
    def get_logs(level: str = "ALL", limit: int = 150) -> JSONResponse:
        entries = get_ring_handler().get_entries(level=level, limit=min(limit, 300))
        return JSONResponse({"logs": entries})

    @app.get("/api/vault")
    def get_vault() -> JSONResponse:
        records = engine._make_archiver().load_local_keys()
        records_sorted = sorted(
            records, key=lambda r: str(r.get("created_at") or ""), reverse=True
        )
        return JSONResponse({"records": records_sorted, "count": len(records_sorted)})

    @app.get("/api/config")
    def get_config() -> JSONResponse:
        return JSONResponse(redact_config(engine.config))

    @app.put("/api/config")
    def put_config(patch: dict[str, Any]) -> JSONResponse:
        try:
            updated = engine.update_config(patch)
            return JSONResponse({"ok": True, "config": redact_config(updated)})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/actions/sync")
    def trigger_sync() -> JSONResponse:
        threading.Thread(target=engine.sync_downloads, daemon=True).start()
        return JSONResponse({"ok": True, "message": "已触发后台追番同步"})

    @app.post("/api/actions/archive-watched")
    def trigger_archive_watched() -> JSONResponse:
        threading.Thread(target=engine.sync_watched_archives, daemon=True).start()
        return JSONResponse({"ok": True, "message": "已触发已看番剧归档检查"})

    @app.post("/api/actions/archive-path")
    def trigger_archive_path(req: ArchivePathRequest) -> JSONResponse:
        raw = req.path.strip()
        if not raw:
            raise HTTPException(status_code=400, detail="路径不能为空")
        threading.Thread(target=engine.archive_file, args=(raw,), daemon=True).start()
        return JSONResponse({"ok": True, "message": f"已提交归档任务: {raw}"})

    @app.post("/api/actions/health")
    def trigger_health() -> JSONResponse:
        health = engine.check_health()
        return JSONResponse({"ok": True, "health": health})

    return app
