"""Tests for episode extraction, subgroup priority scoring, and hybrid AI selection."""

from unittest.mock import MagicMock

from anime_guardian.matcher import (
    HybridMatcher,
    extract_episode_number,
    is_batch_release,
    score_candidate,
)
from anime_guardian.sources.base import TorrentCandidate


def test_episode_extraction_and_batch_detection() -> None:
    assert extract_episode_number("[LoliHouse] Frieren - 05 [WebRip 1080p HEVC].mkv") == 5
    assert extract_episode_number("[桜都字幕组] 某动画 [12v2][1080P][简繁内封]") == 12
    assert extract_episode_number("Show.Name.EP07.1080p.mp4") == 7
    assert extract_episode_number("某动画 第03话 1080p") == 3
    assert is_batch_release("[DBD-Raws][学园孤岛][01-12TV全集][1080P]", ["合集", "全集"]) is True
    assert is_batch_release("[ANi] 某动画 - 05 [1080P]", ["合集", "全集"]) is False


def test_subgroup_priority_scoring_and_rule_fallback() -> None:
    prefs = {
        "subgroup_priority": ["LoliHouse", "ANi", "SweetSub"],
        "resolution_priority": ["1080p", "4K", "720p"],
        "language_priority": ["简日", "简体"],
        "exclude_keywords": ["合集", "全集"],
    }
    c_batch = TorrentCandidate(title="[LoliHouse] Demo [01-12][1080p]", download_url="u0")
    c_low = TorrentCandidate(title="[SweetSub] Demo - 05 [720p][简体]", download_url="u1")
    c_best = TorrentCandidate(title="[LoliHouse] Demo - 05 [1080p][简日]", download_url="u2")

    assert score_candidate(c_batch, 5, prefs)[0] == -1
    assert score_candidate(c_best, 5, prefs)[0] > score_candidate(c_low, 5, prefs)[0]

    matcher = HybridMatcher({"deepseek": {"enabled": False}, "preferences": prefs})
    res = matcher.select_best("Demo", 5, [c_batch, c_low, c_best], prefs=prefs)
    assert res is not None
    assert res.method == "rules"
    assert res.candidate.download_url == "u2"


def test_hybrid_matcher_ai_failure_falls_back_to_rules() -> None:
    prefs = {
        "subgroup_priority": ["ANi"],
        "resolution_priority": ["1080p"],
        "language_priority": ["简体"],
        "exclude_keywords": ["合集"],
    }
    matcher = HybridMatcher(
        {"deepseek": {"enabled": True, "api_key": "fake"}, "preferences": prefs}
    )
    matcher._client = MagicMock()
    matcher._client.chat.completions.create.side_effect = RuntimeError("timeout")

    c1 = TorrentCandidate(title="[ANi] Test - 08 [1080p][简体]", download_url="url_ok")
    res = matcher.select_best("Test", 8, [c1], prefs=prefs)
    assert res is not None
    assert res.method == "rules"
    assert res.candidate.download_url == "url_ok"
