"""Abstract base class for cold archive storage backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class StorageError(Exception):
    """Raised when a cold storage backend fails to verify or upload an archive."""


class StorageBackend(ABC):
    name: str = "base"

    @abstractmethod
    def health_check(self) -> tuple[bool, str]:
        """Verify backend reachability and credentials."""

    @abstractmethod
    def upload(self, local_file: Path, archive_name: str) -> str:
        """Upload local_file as archive_name, verify integrity, and return remote URI/path."""

    @abstractmethod
    def exists(self, archive_name: str) -> bool:
        """Return True if archive_name exists on the destination storage."""
