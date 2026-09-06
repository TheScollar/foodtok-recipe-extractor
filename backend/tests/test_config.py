from pathlib import Path

from app.config import load_settings


def test_defaults(monkeypatch):
    for var in [
        "WHISPER_MODEL", "WHISPER_DEVICE", "WHISPER_COMPUTE_TYPE",
        "PENDING_DIR", "DONE_DIR", "OBSIDIAN_VAULT_PATH", "TMP_DIR", "STATUS_DIR",
    ]:
        monkeypatch.delenv(var, raising=False)

    settings = load_settings()

    assert settings.whisper_model == "small"
    assert settings.whisper_device == "cpu"
    assert settings.whisper_compute_type == "int8"
    assert settings.pending_dir == Path("./pending")
    assert settings.done_dir == Path("./done")
    assert settings.obsidian_vault_path == Path("./vault")
    assert settings.tmp_dir == Path("./tmp")
    assert settings.status_dir == Path("./status")


def test_env_override(monkeypatch):
    monkeypatch.setenv("WHISPER_MODEL", "large-v3")
    monkeypatch.setenv("OBSIDIAN_VAULT_PATH", "/vault/recipes-vault")
    monkeypatch.setenv("STATUS_DIR", "/tmp/status")

    settings = load_settings()

    assert settings.whisper_model == "large-v3"
    assert settings.obsidian_vault_path == Path("/vault/recipes-vault")
    assert settings.status_dir == Path("/tmp/status")
