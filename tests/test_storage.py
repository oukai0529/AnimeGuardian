"""Tests for pluggable cold storage backends: Local, WebDAV, and rclone."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from anime_guardian.storage.local import LocalStorageBackend
from anime_guardian.storage.rclone import RcloneStorageBackend
from anime_guardian.storage.webdav import WebDAVStorageBackend


def test_local_storage_backend(tmp_path: Path) -> None:
    src = tmp_path / "src.7z"
    src.write_bytes(b"archive-bytes")
    dest_dir = tmp_path / "cold"

    backend = LocalStorageBackend({"target_dir": str(dest_dir)})
    ok, _ = backend.health_check()
    assert ok is True

    uri = backend.upload(src, "test_01.7z")
    assert Path(uri).exists()
    assert backend.exists("test_01.7z") is True
    assert backend.exists("missing.7z") is False


def test_webdav_storage_backend(tmp_path: Path) -> None:
    src = tmp_path / "src.7z"
    src.write_bytes(b"webdav-payload")

    backend = WebDAVStorageBackend(
        {
            "url": "https://dav.example.com/dav",
            "username": "u",
            "password": "p",
            "remote_dir": "/AnimeGuardian",
        }
    )

    mkcol_resp = MagicMock(status_code=201)
    put_resp = MagicMock(status_code=201, text="")
    head_resp = MagicMock(status_code=200, headers={"Content-Length": str(src.stat().st_size)})

    with patch("anime_guardian.storage.webdav.requests.request", return_value=mkcol_resp), \
         patch("anime_guardian.storage.webdav.requests.put", return_value=put_resp) as mock_put, \
         patch("anime_guardian.storage.webdav.requests.head", return_value=head_resp):
        uri = backend.upload(src, "ep01.7z")
        assert uri == "webdav:/AnimeGuardian/ep01.7z"
        assert mock_put.called
        assert backend.exists("ep01.7z") is True


def test_rclone_storage_backend(tmp_path: Path) -> None:
    src = tmp_path / "src.7z"
    src.write_bytes(b"rclone-payload")

    backend = RcloneStorageBackend({"binary": "rclone", "remote": "gdrive:AnimeGuardian"})

    copy_res = MagicMock(returncode=0, stdout="", stderr="")
    lsjson_res = MagicMock(
        returncode=0, stdout=f'[{{"Name":"ep01.7z","Size":{src.stat().st_size}}}]', stderr=""
    )

    with patch("anime_guardian.storage.rclone.shutil.which", return_value="/usr/bin/rclone"), \
         patch("anime_guardian.storage.rclone.subprocess.run", side_effect=[copy_res, lsjson_res, lsjson_res]):
        uri = backend.upload(src, "ep01.7z")
        assert uri == "rclone:gdrive:AnimeGuardian/ep01.7z"
        assert backend.exists("ep01.7z") is True
