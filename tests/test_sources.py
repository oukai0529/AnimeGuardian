"""Tests for Bangumi 401 auto-refresh with chii.in fallback and local watchlist source."""

from unittest.mock import MagicMock

from anime_guardian.sources.bangumi import BangumiSource, LocalWatchlistSource


def test_bangumi_401_auto_refresh_with_chii_fallback() -> None:
    refreshed: list[tuple[str, str]] = []
    cfg = {
        "bangumi": {
            "app_id": "bgm_app",
            "app_secret": "bgm_sec",
            "access_token": "old_tok",
            "refresh_token": "old_ref",
            "base_url": "https://api.bgm.tv",
            "oauth_url": "https://bgm.tv",
            "oauth_fallback_url": "https://chii.in",
        }
    }
    src = BangumiSource(cfg, on_token_refresh=lambda a, r: refreshed.append((a, r)))

    resp_401 = MagicMock(status_code=401, text="expired")
    resp_ok_me = MagicMock(status_code=200)
    resp_ok_me.json.return_value = {"id": 42, "nickname": "Tester"}

    resp_refresh_fail = MagicMock(status_code=520, text="cf error")
    resp_refresh_ok = MagicMock(status_code=200)
    resp_refresh_ok.json.return_value = {"access_token": "new_tok", "refresh_token": "new_ref"}

    src.session.request = MagicMock(side_effect=[resp_401, resp_ok_me])
    src.session.post = MagicMock(side_effect=[resp_refresh_fail, resp_refresh_ok])

    ok, msg = src.health_check()
    assert ok is True
    assert "Tester" in msg
    assert refreshed == [("new_tok", "new_ref")]
    assert cfg["bangumi"]["access_token"] == "new_tok"
    # Verify fallback hit chii.in
    assert "chii.in" in src.session.post.call_args_list[1].args[0]


def test_local_watchlist_source() -> None:
    cfg = {
        "tracker": {
            "provider": "local",
            "local_watchlist": [
                {"id": "1", "title": "芙莉莲", "ep_status": 5, "total_eps": 28, "status": "watching"},
                {"id": "2", "title": "幸运星", "ep_status": 24, "total_eps": 24, "status": "watched"},
            ],
        }
    }
    src = LocalWatchlistSource(cfg)
    assert len(src.get_watching_list()) == 1
    assert src.get_watching_list()[0].title == "芙莉莲"
    assert len(src.get_watched_list()) == 1
