"""Mikan Project and custom RSS feed source with proper URL encoding and retries."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import feedparser
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from anime_guardian.sources.base import TorrentCandidate

logger = logging.getLogger("anime_guardian.sources.rss")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


class MikanRSSSource:
    def __init__(self, config: dict[str, Any]) -> None:
        rss_cfg = config.get("rss") or {}
        self.base_url = str(rss_cfg.get("mikan_base_url") or "https://mikanani.me").rstrip("/")
        self.custom_feeds: list[str] = [
            str(u).strip() for u in (rss_cfg.get("custom_feeds") or []) if str(u).strip()
        ]
        self.session = requests.Session()
        retry = Retry(
            total=3,
            backoff_factor=0.6,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(["GET"]),
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _parse_url(self, url: str, source_name: str) -> list[TorrentCandidate]:
        headers = {"User-Agent": DEFAULT_UA}
        try:
            resp = self.session.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                logger.warning("[%s] HTTP %s: %s", source_name, resp.status_code, url)
                return []
            feed = feedparser.parse(resp.content)
        except Exception as exc:
            logger.warning("[%s] 请求 RSS 失败 (%s): %s", source_name, url, exc)
            return []

        candidates: list[TorrentCandidate] = []
        for entry in feed.entries:
            title = str(getattr(entry, "title", "") or "").strip()
            if not title:
                continue
            dl_url = str(getattr(entry, "link", "") or "").strip()
            size = ""
            enclosures = getattr(entry, "enclosures", None) or []
            if enclosures:
                enc = enclosures[0]
                if enc.get("href"):
                    dl_url = str(enc["href"]).strip()
                if enc.get("length"):
                    try:
                        mb = int(enc["length"]) / (1024 * 1024)
                        size = f"{mb:.1f} MB"
                    except (TypeError, ValueError):
                        pass
            if not dl_url:
                continue
            candidates.append(
                TorrentCandidate(
                    title=title,
                    download_url=dl_url,
                    size=size,
                    published=str(getattr(entry, "published", "") or ""),
                    source=source_name,
                )
            )
        return candidates

    def search(self, keyword: str) -> list[TorrentCandidate]:
        encoded = quote(keyword.strip(), safe="")
        url = f"{self.base_url}/RSS/Search?searchstr={encoded}"
        results = self._parse_url(url, "mikan")

        # Also check any user-configured custom RSS feeds, filtering loosely by keyword tokens
        tokens = [t.lower() for t in keyword.strip().split() if t.strip()]
        for feed_url in self.custom_feeds:
            feed_items = self._parse_url(feed_url, "custom_rss")
            for item in feed_items:
                low = item.title.lower()
                if any(tok in low for tok in tokens):
                    results.append(item)

        # Deduplicate by download_url
        seen: set[str] = set()
        unique: list[TorrentCandidate] = []
        for c in results:
            if c.download_url not in seen:
                seen.add(c.download_url)
                unique.append(c)
        return unique

    def download_torrent_bytes(self, url: str) -> bytes:
        resp = self.session.get(url, headers={"User-Agent": DEFAULT_UA}, timeout=25)
        if resp.status_code != 200:
            raise RuntimeError(f"下载种子失败 (HTTP {resp.status_code}): {url}")
        return resp.content
