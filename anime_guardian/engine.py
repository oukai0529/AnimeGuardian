"""Core orchestration engine connecting tracker, RSS, AI matcher, qBt, archiver & storage."""

from __future__ import annotations

import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Optional

from anime_guardian.archiver import Archiver, convert_win_path_to_local
from anime_guardian.config import (
    load_config,
    merge_config_update,
    resolve_data_path,
    save_config,
)
from anime_guardian.downloader import QBittorrentClient
from anime_guardian.logging_utils import get_ring_handler, setup_logging
from anime_guardian.matcher import HybridMatcher, extract_episode_number, load_effective_preferences
from anime_guardian.notifier import send_notification
from anime_guardian.sources.bangumi import create_tracker_source
from anime_guardian.sources.rss import MikanRSSSource
from anime_guardian.state import StateStore
from anime_guardian.storage import create_storage_backend
from anime_guardian.storage.base import StorageError

logger = logging.getLogger("anime_guardian.engine")


class AnimeGuardianEngine:
    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.config_path = config_path
        self.config = load_config(config_path)
        log_file = resolve_data_path(self.config, "anime_guardian.log")
        setup_logging(log_file)

        self.state = StateStore(resolve_data_path(self.config, "state.json"))
        self._run_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._scheduler_thread: Optional[threading.Thread] = None
        self._running_task: Optional[str] = None
        self._last_watching: list[dict[str, Any]] = []

    def reload_config(self) -> dict[str, Any]:
        self.config = load_config(self.config_path)
        return self.config

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        updated = merge_config_update(self.config, patch)
        save_config(updated, self.config_path)
        self.config = updated
        logger.info("配置已更新并保存。")
        return self.config

    def _on_bangumi_token_refresh(self, access_token: str, refresh_token: str) -> None:
        self.config["bangumi"]["access_token"] = access_token
        self.config["bangumi"]["refresh_token"] = refresh_token
        save_config(self.config, self.config_path)

    def _make_tracker(self):
        return create_tracker_source(self.config, on_token_refresh=self._on_bangumi_token_refresh)

    def _make_downloader(self) -> QBittorrentClient:
        return QBittorrentClient(self.config)

    def _make_archiver(self) -> Archiver:
        return Archiver(self.config)

    def _make_storage(self):
        return create_storage_backend(self.config)

    def _make_matcher(self) -> HybridMatcher:
        return HybridMatcher(self.config)

    def check_health(self) -> dict[str, dict[str, Any]]:
        results: dict[str, dict[str, Any]] = {}

        tracker = self._make_tracker()
        ok, msg = tracker.health_check()
        results["tracker"] = {"name": f"追番源 ({tracker.name})", "ok": ok, "message": msg}

        qbt = self._make_downloader()
        ok, msg = qbt.health_check()
        results["qbittorrent"] = {"name": "qBittorrent", "ok": ok, "message": msg}

        ds_cfg = self.config.get("deepseek") or {}
        if ds_cfg.get("enabled") and ds_cfg.get("api_key"):
            results["deepseek"] = {"name": "DeepSeek AI", "ok": True, "message": f"已启用 ({ds_cfg.get('model')})"}
        else:
            results["deepseek"] = {"name": "DeepSeek AI", "ok": True, "message": "未启用（使用本地规则筛选）"}

        archiver = self._make_archiver()
        ok, msg = archiver.health_check_gist()
        results["gist"] = {"name": "GitHub Gist", "ok": ok, "message": msg}

        storage = self._make_storage()
        ok, msg = storage.health_check()
        results["storage"] = {"name": f"冷备存储 ({storage.name})", "ok": ok, "message": msg}

        self.state.set_health(results)
        return results

    def sync_downloads(self) -> dict[str, Any]:
        if not self._run_lock.acquire(blocking=False):
            return {"skipped": True, "reason": f"已有任务运行中: {self._running_task}"}

        self._running_task = "sync_downloads"
        summary: dict[str, Any] = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "checked": 0,
            "queued": 0,
            "skipped_dup": 0,
            "not_found": 0,
            "errors": [],
        }
        try:
            logger.info("========== 开始追番同步 ==========")
            tracker = self._make_tracker()
            watching = tracker.get_watching_list()
            self._last_watching = [
                {
                    "subject_id": item.subject_id,
                    "title": item.title,
                    "ep_status": item.ep_status,
                    "next_ep": item.ep_status + 1,
                    "total_eps": item.total_eps,
                }
                for item in watching
            ]
            logger.info("获取到 %d 部在追番剧。", len(watching))

            rss = MikanRSSSource(self.config)
            matcher = self._make_matcher()
            prefs = load_effective_preferences(self.config)
            qbt = self._make_downloader()
            dl_dir = str((self.config.get("paths") or {}).get("download_dir") or "")

            for item in watching:
                next_ep = item.ep_status + 1
                if item.total_eps and next_ep > item.total_eps:
                    continue
                summary["checked"] += 1

                if self.state.has_episode(item.subject_id, next_ep):
                    summary["skipped_dup"] += 1
                    logger.info("[跳过] 《%s》EP%02d 已在状态库记录", item.title, next_ep)
                    continue

                if qbt.has_existing_episode(item.title, next_ep):
                    summary["skipped_dup"] += 1
                    self.state.upsert_episode(
                        item.subject_id, next_ep, title=item.title, status="downloading"
                    )
                    logger.info("[跳过] 《%s》EP%02d 已在 qBittorrent 队列中", item.title, next_ep)
                    continue

                # Precise search first, fallback to broad title search
                candidates = rss.search(f"{item.title} {next_ep:02d}")
                if not candidates:
                    candidates = rss.search(item.title)
                if not candidates and item.title_orig and item.title_orig != item.title:
                    candidates = rss.search(f"{item.title_orig} {next_ep:02d}")

                if not candidates:
                    summary["not_found"] += 1
                    logger.info("[未找到] 《%s》EP%02d 暂无 RSS 结果", item.title, next_ep)
                    continue

                best = matcher.select_best(item.title, next_ep, candidates, prefs=prefs)
                if not best:
                    summary["not_found"] += 1
                    logger.info("[未匹配] 《%s》EP%02d 暂无符合规则的单集资源", item.title, next_ep)
                    continue

                logger.info(
                    "[选中] 《%s》EP%02d (%s) -> %s [%s]",
                    item.title,
                    next_ep,
                    best.method,
                    best.candidate.title,
                    best.reason,
                )
                try:
                    torrent_bytes = rss.download_torrent_bytes(best.candidate.download_url)
                    t_hash = qbt.add_torrent_bytes(
                        torrent_bytes,
                        save_path=dl_dir,
                        tags=["AnimeGuardian", item.title],
                    )
                    self.state.upsert_episode(
                        item.subject_id,
                        next_ep,
                        title=item.title,
                        status="queued",
                        torrent_title=best.candidate.title,
                        torrent_hash=t_hash or "",
                        subgroup=best.subgroup,
                        downloaded_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                    )
                    summary["queued"] += 1
                    send_notification(
                        self.config,
                        "AnimeGuardian 已添加新番",
                        f"《{item.title}》第 {next_ep} 集 ({best.subgroup or '未知字幕组'})",
                    )
                except Exception as exc:
                    msg = f"推送《{item.title}》EP{next_ep:02d} 失败: {exc}"
                    logger.error(msg)
                    summary["errors"].append(msg)

            self.state.set_last_sync(summary)
            self.state.set_last_error(summary["errors"][0] if summary["errors"] else None)
            logger.info(
                "同步完成: 检查 %d / 新增 %d / 去重跳过 %d / 未找到 %d / 错误 %d",
                summary["checked"],
                summary["queued"],
                summary["skipped_dup"],
                summary["not_found"],
                len(summary["errors"]),
            )
            return summary
        except Exception as exc:
            err = f"追番同步异常: {exc}"
            logger.exception(err)
            summary["errors"].append(err)
            self.state.set_last_error(err)
            send_notification(self.config, "AnimeGuardian 同步出错", err, level="error")
            return summary
        finally:
            self._running_task = None
            self._run_lock.release()

    def archive_file(
        self,
        raw_path: str,
        subject_id: Optional[int | str] = None,
        episode: Optional[int] = None,
    ) -> dict[str, Any]:
        """Encrypt, sync key to Gist/local vault, upload to configured storage, and clean up safely."""
        if not (self.config.get("archive") or {}).get("enabled", True):
            return {"success": False, "error": "archive.enabled 为 false，已跳过归档。"}

        archiver = self._make_archiver()
        storage = self._make_storage()

        outcome = archiver.archive_path(raw_path)
        if not outcome.success:
            logger.error("归档加密失败 (%s): %s", raw_path, outcome.error)
            self.state.set_last_error(outcome.error)
            send_notification(self.config, "AnimeGuardian 归档失败", outcome.error, level="error")
            return {"success": False, "error": outcome.error}

        remote_uris: list[str] = []
        upload_ok = True
        upload_error = ""
        try:
            for vol_str in outcome.volumes:
                vol_path = Path(vol_str)
                uri = storage.upload(vol_path, vol_path.name)
                remote_uris.append(uri)
        except StorageError as exc:
            upload_ok = False
            upload_error = str(exc)
            logger.error("冷备上传失败 (%s): %s", outcome.archive_name, upload_error)
            self.state.set_last_error(upload_error)
            send_notification(self.config, "AnimeGuardian 上传失败", upload_error, level="error")

        # Only remove temp .7z after verified upload
        if upload_ok and (self.config.get("archive") or {}).get("delete_archive_after_upload", True):
            for vol_str in outcome.volumes:
                vol_path = Path(vol_str)
                if vol_path.exists():
                    try:
                        vol_path.unlink()
                    except OSError as exc:
                        logger.warning("清理临时压缩包失败: %s", exc)

        # Optional deletion of original media (default False for safety)
        local_src = Path(convert_win_path_to_local(raw_path))
        if upload_ok and (self.config.get("archive") or {}).get("delete_original", False):
            try:
                if local_src.is_file():
                    local_src.unlink()
                elif local_src.is_dir():
                    shutil.rmtree(local_src)
                logger.info("已按配置删除原始文件: %s", local_src.name)
            except OSError as exc:
                logger.warning("删除原始文件失败: %s", exc)

        now = time.strftime("%Y-%m-%d %H:%M:%S")
        history_entry = {
            "original_name": outcome.original_name,
            "archive_name": outcome.archive_name,
            "md5": outcome.md5,
            "size_bytes": outcome.size_bytes,
            "storage_backend": storage.name,
            "remote_path": remote_uris[0] if remote_uris else "",
            "cloud_key_synced": outcome.cloud_synced,
            "upload_ok": upload_ok,
            "error": upload_error,
            "created_at": now,
        }
        self.state.add_archive_history(history_entry)

        if subject_id is not None and episode is not None and upload_ok:
            self.state.upsert_episode(
                subject_id,
                episode,
                status="archived",
                local_path=str(local_src),
                archive_name=outcome.archive_name,
                storage_uri=remote_uris[0] if remote_uris else "",
                archived_at=now,
            )

        if upload_ok:
            send_notification(
                self.config,
                "AnimeGuardian 归档完成",
                f"{outcome.original_name} → {storage.name} ({outcome.archive_name})",
            )

        return {
            "success": upload_ok,
            "archive_name": outcome.archive_name,
            "remote_paths": remote_uris,
            "cloud_key_synced": outcome.cloud_synced,
            "error": upload_error,
        }

    def sync_watched_archives(self) -> dict[str, Any]:
        """Archive episodes marked as watched on tracker when archive.mode includes on_watched."""
        mode = str((self.config.get("archive") or {}).get("mode") or "on_download").lower()
        if mode not in ("on_watched", "both"):
            return {"skipped": True, "reason": f"当前归档模式为 {mode}，跳过已看自动归档。"}

        if not self._run_lock.acquire(blocking=False):
            return {"skipped": True, "reason": f"已有任务运行中: {self._running_task}"}

        self._running_task = "sync_watched_archives"
        archived_count = 0
        errors: list[str] = []
        try:
            tracker = self._make_tracker()
            watched_progress: dict[str, int] = {}
            for item in tracker.get_watching_list():
                watched_progress[str(item.subject_id)] = item.ep_status
            for item in tracker.get_watched_list():
                watched_progress[str(item.subject_id)] = max(
                    watched_progress.get(str(item.subject_id), 0), item.total_eps or item.ep_status or 9999
                )

            # Match against tracked episodes that have local_path or matching qBt content_path
            qbt_torrents: list[dict[str, Any]] = []
            try:
                qbt_torrents = self._make_downloader().list_torrents(category_only=False)
            except Exception:
                pass

            for ep_rec in self.state.list_episodes():
                if ep_rec.get("status") == "archived":
                    continue
                sid = str(ep_rec.get("subject_id"))
                ep_num = int(ep_rec.get("episode") or 0)
                if sid not in watched_progress or ep_num > watched_progress[sid]:
                    continue

                local_path = str(ep_rec.get("local_path") or "")
                if not local_path and ep_rec.get("torrent_hash"):
                    for t in qbt_torrents:
                        if t["hash"] == ep_rec["torrent_hash"] and t["progress"] >= 100.0:
                            local_path = t["content_path"]
                            break
                if not local_path:
                    continue

                resolved = Path(convert_win_path_to_local(local_path))
                if not resolved.exists():
                    continue

                res = self.archive_file(str(resolved), subject_id=ep_rec["subject_id"], episode=ep_num)
                if res["success"]:
                    archived_count += 1
                    self.state.upsert_episode(
                        ep_rec["subject_id"],
                        ep_num,
                        watched_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                    )
                else:
                    errors.append(res.get("error") or "未知归档错误")

            return {"archived": archived_count, "errors": errors}
        finally:
            self._running_task = None
            self._run_lock.release()

    def cleanup_expired_originals(self) -> dict[str, Any]:
        """TTL cleanup: only deletes local originals after N days AND verified remote archive."""
        days = int((self.config.get("archive") or {}).get("cleanup_original_after_days") or 0)
        if days <= 0:
            return {"skipped": True, "deleted": 0}

        storage = self._make_storage()
        cutoff = time.time() - days * 86400
        deleted = 0

        for ep_rec in self.state.list_episodes():
            if ep_rec.get("status") != "archived":
                continue
            archived_at = str(ep_rec.get("archived_at") or "")
            local_path = str(ep_rec.get("local_path") or "")
            archive_name = str(ep_rec.get("archive_name") or "")
            if not (archived_at and local_path and archive_name):
                continue
            try:
                ts = time.mktime(time.strptime(archived_at, "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                continue
            if ts > cutoff:
                continue

            # CRITICAL SAFETY CHECK: verify remote backup still exists before deleting original
            if not storage.exists(archive_name):
                logger.warning("TTL 清理中止：远端未检测到备份 %s", archive_name)
                continue

            target = Path(convert_win_path_to_local(local_path))
            if not target.exists():
                continue
            try:
                if target.is_file():
                    target.unlink()
                elif target.is_dir():
                    shutil.rmtree(target)
                deleted += 1
                logger.info("TTL 已清理超期源文件 (%d 天): %s", days, target.name)
            except OSError as exc:
                logger.warning("TTL 清理失败 (%s): %s", target, exc)

        return {"deleted": deleted}

    def run_cycle(self) -> dict[str, Any]:
        dl = self.sync_downloads()
        ar = self.sync_watched_archives()
        cl = self.cleanup_expired_originals()
        return {"downloads": dl, "watched_archives": ar, "cleanup": cl}

    def start_scheduler(self) -> None:
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        self._stop_event.clear()

        def loop() -> None:
            logger.info("后台定时调度已启动。")
            while not self._stop_event.is_set():
                interval = max(5, int((self.config.get("scheduler") or {}).get("interval_minutes") or 30))
                self.run_cycle()
                if self._stop_event.wait(interval * 60):
                    break

        self._scheduler_thread = threading.Thread(target=loop, daemon=True, name="ag-scheduler")
        self._scheduler_thread.start()

    def stop_scheduler(self) -> None:
        self._stop_event.set()

    def get_dashboard_status(self) -> dict[str, Any]:
        snap = self.state.snapshot()
        torrents: list[dict[str, Any]] = []
        try:
            torrents = self._make_downloader().list_torrents(category_only=True)
        except Exception:
            pass

        return {
            "version": "2.0.0",
            "scheduler_active": bool(self._scheduler_thread and self._scheduler_thread.is_alive()),
            "running_task": self._running_task,
            "interval_minutes": int((self.config.get("scheduler") or {}).get("interval_minutes") or 30),
            "storage_backend": str((self.config.get("storage") or {}).get("backend") or "local"),
            "archive_mode": str((self.config.get("archive") or {}).get("mode") or "on_download"),
            "health": snap.get("health") or {},
            "last_sync": snap.get("last_sync"),
            "last_error": snap.get("last_error"),
            "recent_errors": get_ring_handler().get_recent_errors(limit=5),
            "watching": self._last_watching,
            "active_torrents": torrents,
            "episodes": self.state.list_episodes()[:50],
            "archives": self.state.list_archives(limit=30),
        }
