"""Tests for real 7z encryption and Gist anti-wipe safety."""

import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from anime_guardian.archiver import Archiver, GistSyncError


def test_gist_sync_never_overwrites_on_get_failure(tmp_path: Path) -> None:
    cfg = {
        "paths": {"data_dir": str(tmp_path / "data")},
        "archive": {"temp_dir": str(tmp_path / "tmp"), "seven_zip_path": "7z"},
        "github": {"token": "tok", "gist_id": "gid", "gist_filename": "keys_db.json"},
    }
    archiver = Archiver(cfg)
    mock_sess = MagicMock()
    mock_sess.get.side_effect = requests.ConnectionError("offline")

    with patch("anime_guardian.archiver._github_session", return_value=mock_sess):
        with pytest.raises(GistSyncError):
            archiver.sync_record_to_gist(
                {"original_name": "a", "archive_name": "a.7z", "md5": "m1", "password": "pw"}
            )
    mock_sess.patch.assert_not_called()


@pytest.mark.skipif(not shutil.which("7z"), reason="7z not installed")
def test_real_7z_archive_saves_local_vault(tmp_path: Path) -> None:
    media = tmp_path / "ep01.mkv"
    media.write_bytes(b"FAKE_VIDEO_DATA" * 100)

    cfg = {
        "paths": {"data_dir": str(tmp_path / "data")},
        "archive": {
            "temp_dir": str(tmp_path / "tmp"),
            "seven_zip_path": "7z",
            "compression_level": 0,
            "split_size": "",
        },
        "github": {"token": "", "gist_id": "", "gist_filename": "keys_db.json"},
    }
    archiver = Archiver(cfg)
    outcome = archiver.archive_path(str(media))

    assert outcome.success is True
    assert Path(outcome.archive_path).exists()
    assert outcome.cloud_synced is False
    local_keys = archiver.load_local_keys()
    assert len(local_keys) == 1
    assert local_keys[0]["md5"] == outcome.md5
    assert local_keys[0]["password"] == outcome.password
