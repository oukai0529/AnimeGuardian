"""Tests for config loading, redaction, and secret-preserving updates."""

from pathlib import Path

from anime_guardian.config import (
    MASK,
    load_config,
    merge_config_update,
    redact_config,
    save_config,
)


def test_config_roundtrip_and_redact(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = load_config(cfg_path)
    cfg["bangumi"]["access_token"] = "secret_bgm_tok"
    cfg["deepseek"]["api_key"] = "sk-secret123"
    cfg["storage"]["webdav"]["password"] = "davpass"
    save_config(cfg, cfg_path)

    reloaded = load_config(cfg_path)
    redacted = redact_config(reloaded)
    assert redacted["bangumi"]["access_token"] == MASK
    assert redacted["deepseek"]["api_key"] == MASK
    assert redacted["storage"]["webdav"]["password"] == MASK

    # Updating unrelated field while keeping MASK must preserve real secret
    patch = {
        "bangumi": {"access_token": MASK},
        "storage": {"backend": "webdav", "webdav": {"password": MASK, "url": "https://dav.local"}},
        "scheduler": {"interval_minutes": 15},
    }
    merged = merge_config_update(reloaded, patch)
    assert merged["bangumi"]["access_token"] == "secret_bgm_tok"
    assert merged["storage"]["webdav"]["password"] == "davpass"
    assert merged["storage"]["backend"] == "webdav"
    assert merged["scheduler"]["interval_minutes"] == 15
