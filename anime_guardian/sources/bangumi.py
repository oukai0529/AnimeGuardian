"""Bangumi API tracker (with auto OAuth token refresh + chii.in fallback) and local fallback."""

from __future__ import annotations

import logging
import webbrowser
from typing import Any, Callable, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from anime_guardian.sources.base import AnimeItem, TrackerSource

logger = logging.getLogger("anime_guardian.sources.bangumi")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 AnimeGuardian/2.0"
)


def _build_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST"]),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


class BangumiSource(TrackerSource):
    name = "bangumi"

    def __init__(
        self,
        config: dict[str, Any],
        on_token_refresh: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.cfg = config.get("bangumi") or {}
        self.on_token_refresh = on_token_refresh
        self.session = _build_session()
        self._user_id: Optional[int] = None

    @property
    def base_url(self) -> str:
        return str(self.cfg.get("base_url") or "https://api.bgm.tv").rstrip("/")

    def _headers(self) -> dict[str, str]:
        token = str(self.cfg.get("access_token") or "").strip()
        headers = {"User-Agent": DEFAULT_UA, "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def refresh_token(self) -> bool:
        """Attempt OAuth refresh_token renewal against bgm.tv with chii.in fallback."""
        app_id = str(self.cfg.get("app_id") or "").strip()
        app_secret = str(self.cfg.get("app_secret") or "").strip()
        refresh_tok = str(self.cfg.get("refresh_token") or "").strip()
        if not (app_id and app_secret and refresh_tok):
            logger.warning("Bangumi 缺少 app_id / app_secret / refresh_token，无法自动续期。")
            return False

        oauth_bases = [
            str(self.cfg.get("oauth_url") or "https://bgm.tv").rstrip("/"),
            str(self.cfg.get("oauth_fallback_url") or "https://chii.in").rstrip("/"),
        ]
        # Deduplicate preserving order
        seen: list[str] = []
        for u in oauth_bases:
            if u and u not in seen:
                seen.append(u)

        payload = {
            "grant_type": "refresh_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "refresh_token": refresh_tok,
            "redirect_uri": "http://localhost",
        }
        headers = {
            "User-Agent": DEFAULT_UA,
            "Content-Type": "application/x-www-form-urlencoded",
        }

        for base in seen:
            url = f"{base}/oauth/access_token"
            try:
                logger.info("正在尝试通过 %s 刷新 Bangumi Token...", base)
                resp = self.session.post(url, headers=headers, data=payload, timeout=15)
                if resp.status_code == 200:
                    data = resp.json()
                    new_access = data.get("access_token")
                    new_refresh = data.get("refresh_token") or refresh_tok
                    if new_access:
                        self.cfg["access_token"] = new_access
                        self.cfg["refresh_token"] = new_refresh
                        if self.on_token_refresh:
                            self.on_token_refresh(new_access, new_refresh)
                        logger.info("Bangumi Token 自动续期成功 (%s)。", base)
                        return True
                else:
                    logger.warning("Bangumi Token 刷新返回 HTTP %s (%s)", resp.status_code, base)
            except requests.RequestException as exc:
                logger.warning("Bangumi Token 刷新连接失败 (%s): %s", base, exc)

        return False

    def _request_with_refresh(
        self, method: str, path: str, params: Optional[dict[str, Any]] = None
    ) -> requests.Response:
        url = f"{self.base_url}{path}"
        resp = self.session.request(
            method, url, headers=self._headers(), params=params, timeout=15
        )
        if resp.status_code == 401:
            logger.warning("Bangumi Token 已过期 (HTTP 401)，正在尝试自动续期...")
            if self.refresh_token():
                resp = self.session.request(
                    method, url, headers=self._headers(), params=params, timeout=15
                )
        return resp

    def _get_user_id(self) -> int:
        if self._user_id is not None:
            return self._user_id
        resp = self._request_with_refresh("GET", "/v0/me")
        if resp.status_code != 200:
            raise RuntimeError(f"Bangumi /v0/me 失败 (HTTP {resp.status_code}): {resp.text[:160]}")
        uid = resp.json().get("id")
        if not uid:
            raise RuntimeError("Bangumi /v0/me 未返回用户 ID。")
        self._user_id = int(uid)
        return self._user_id

    def _fetch_collections(self, collection_type: int, status_label: str) -> list[AnimeItem]:
        uid = self._get_user_id()
        items: list[AnimeItem] = []
        offset = 0
        limit = 50
        while True:
            resp = self._request_with_refresh(
                "GET",
                f"/v0/users/{uid}/collections",
                params={"subject_type": 2, "type": collection_type, "limit": limit, "offset": offset},
            )
            if resp.status_code != 200:
                raise RuntimeError(
                    f"获取 Bangumi 列表失败 (HTTP {resp.status_code}): {resp.text[:160]}"
                )
            body = resp.json()
            rows = body.get("data") or []
            for row in rows:
                subject = row.get("subject") or {}
                sid = subject.get("id") or row.get("subject_id")
                name_cn = str(subject.get("name_cn") or "").strip()
                name_orig = str(subject.get("name") or "").strip()
                title = name_cn or name_orig
                if not title or sid is None:
                    continue
                items.append(
                    AnimeItem(
                        subject_id=sid,
                        title=title,
                        title_orig=name_orig,
                        ep_status=int(row.get("ep_status") or 0),
                        total_eps=int(subject.get("eps") or 0),
                        status=status_label,
                    )
                )
            if len(rows) < limit:
                break
            offset += limit
            if offset >= 200:  # Safety cap
                break
        return items

    def get_watching_list(self) -> list[AnimeItem]:
        return self._fetch_collections(collection_type=3, status_label="watching")

    def get_watched_list(self) -> list[AnimeItem]:
        return self._fetch_collections(collection_type=2, status_label="watched")

    def health_check(self) -> tuple[bool, str]:
        if not str(self.cfg.get("access_token") or "").strip():
            return False, "未配置 Bangumi access_token（可运行 --bangumi-auth 或切换至本地追番源）。"
        try:
            resp = self._request_with_refresh("GET", "/v0/me")
            if resp.status_code == 200:
                nick = resp.json().get("nickname") or resp.json().get("username") or "OK"
                return True, f"已登录 Bangumi 用户: {nick}"
            return False, f"Bangumi API 返回 HTTP {resp.status_code}"
        except Exception as exc:
            return False, f"Bangumi 连接失败: {exc}"

    def run_oauth_wizard(self) -> tuple[str, str]:
        """Interactive CLI OAuth flow replacing the old tools/get_token.py script."""
        app_id = str(self.cfg.get("app_id") or "").strip()
        app_secret = str(self.cfg.get("app_secret") or "").strip()
        if not app_id or not app_secret:
            raise ValueError("请先在 config.json 中填写 bangumi.app_id 和 bangumi.app_secret。")

        oauth_base = str(self.cfg.get("oauth_url") or "https://bgm.tv").rstrip("/")
        auth_url = f"{oauth_base}/oauth/authorize?client_id={app_id}&response_type=code&redirect_uri=http://localhost"
        print(f"\n请打开浏览器访问以下链接并点击授权:\n{auth_url}\n")
        try:
            webbrowser.open(auth_url)
        except Exception:
            pass

        code = input("授权后请粘贴地址栏 code= 后面的字符: ").strip()
        if "code=" in code:
            code = code.split("code=", 1)[1].split("&", 1)[0].strip()
        if not code:
            raise ValueError("未输入有效的 authorization code。")

        for base in (oauth_base, str(self.cfg.get("oauth_fallback_url") or "https://chii.in").rstrip("/")):
            try:
                resp = self.session.post(
                    f"{base}/oauth/access_token",
                    headers={"User-Agent": DEFAULT_UA, "Content-Type": "application/x-www-form-urlencoded"},
                    data={
                        "grant_type": "authorization_code",
                        "client_id": app_id,
                        "client_secret": app_secret,
                        "code": code,
                        "redirect_uri": "http://localhost",
                    },
                    timeout=15,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    access_tok = data["access_token"]
                    refresh_tok = data["refresh_token"]
                    self.cfg["access_token"] = access_tok
                    self.cfg["refresh_token"] = refresh_tok
                    if self.on_token_refresh:
                        self.on_token_refresh(access_tok, refresh_tok)
                    return access_tok, refresh_tok
                print(f"[{base}] 返回 HTTP {resp.status_code}: {resp.text[:200]}")
            except requests.RequestException as exc:
                print(f"[{base}] 连接失败: {exc}")

        raise RuntimeError(
            "所有 OAuth 节点均请求失败。如遇 Cloudflare 520 拦截，可在已登录的 chii.in 浏览器控制台使用 fetch() 手动换取 token 后填入 config.json。"
        )


class LocalWatchlistSource(TrackerSource):
    """Fallback tracker reading tracker.local_watchlist directly from config.json."""

    name = "local"

    def __init__(self, config: dict[str, Any]) -> None:
        self.entries = list((config.get("tracker") or {}).get("local_watchlist") or [])

    def _to_items(self, target_status: str) -> list[AnimeItem]:
        out: list[AnimeItem] = []
        for idx, entry in enumerate(self.entries):
            if not isinstance(entry, dict) or not entry.get("title"):
                continue
            st = str(entry.get("status") or "watching")
            if st != target_status:
                continue
            out.append(
                AnimeItem(
                    subject_id=entry.get("id") or f"local_{idx}",
                    title=str(entry["title"]).strip(),
                    title_orig=str(entry.get("title_orig") or ""),
                    ep_status=int(entry.get("ep_status") or 0),
                    total_eps=int(entry.get("total_eps") or 0),
                    status=st,
                )
            )
        return out

    def get_watching_list(self) -> list[AnimeItem]:
        return self._to_items("watching")

    def get_watched_list(self) -> list[AnimeItem]:
        return self._to_items("watched")

    def health_check(self) -> tuple[bool, str]:
        return True, f"本地追番清单模式（共 {len(self.entries)} 部配置条目）"


def create_tracker_source(
    config: dict[str, Any],
    on_token_refresh: Optional[Callable[[str, str], None]] = None,
) -> TrackerSource:
    provider = str((config.get("tracker") or {}).get("provider") or "bangumi").strip().lower()
    if provider == "local":
        return LocalWatchlistSource(config)
    return BangumiSource(config, on_token_refresh=on_token_refresh)
