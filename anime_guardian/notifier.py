"""Notification helpers (optional JSON webhook and WSL Windows toast)."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from typing import Any

import requests

logger = logging.getLogger("anime_guardian.notifier")


def _is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open("/proc/version", "r", encoding="utf-8") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def send_notification(
    config: dict[str, Any],
    title: str,
    body: str,
    level: str = "info",
) -> None:
    notif_cfg = config.get("notifications") or {}

    webhook_url = str(notif_cfg.get("webhook_url") or "").strip()
    if webhook_url:
        try:
            requests.post(
                webhook_url,
                json={"title": title, "body": body, "content": f"{title}\n{body}", "level": level},
                timeout=8,
            )
        except Exception as exc:
            logger.warning("Webhook 通知发送失败: %s", exc)

    if notif_cfg.get("wsl_toast") and _is_wsl() and shutil.which("powershell.exe"):
        safe_title = title.replace("'", " ")
        safe_body = body.replace("'", " ")
        ps_script = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
            "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
            f"$t.GetElementsByTagName('text')[0].AppendChild($t.CreateTextNode('{safe_title}')) > $null;"
            f"$t.GetElementsByTagName('text')[1].AppendChild($t.CreateTextNode('{safe_body}')) > $null;"
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('AnimeGuardian').Show([Windows.UI.Notifications.ToastNotification]::new($t));"
        )
        try:
            subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            logger.debug("WSL Toast 通知跳过: %s", exc)
