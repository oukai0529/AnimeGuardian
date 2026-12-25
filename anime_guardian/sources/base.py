"""Abstract tracker source and normalized data models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AnimeItem:
    subject_id: int | str
    title: str
    title_orig: str = ""
    ep_status: int = 0
    total_eps: int = 0
    status: str = "watching"  # "watching" | "watched"


@dataclass
class TorrentCandidate:
    title: str
    download_url: str
    size: str = ""
    published: str = ""
    source: str = "mikan"
    extra: dict[str, Any] = field(default_factory=dict)


class TrackerSource(ABC):
    name: str = "base"

    @abstractmethod
    def get_watching_list(self) -> list[AnimeItem]:
        """Return currently watching anime items."""

    @abstractmethod
    def get_watched_list(self) -> list[AnimeItem]:
        """Return completed/watched anime items."""

    @abstractmethod
    def health_check(self) -> tuple[bool, str]:
        """Return (ok, message)."""
