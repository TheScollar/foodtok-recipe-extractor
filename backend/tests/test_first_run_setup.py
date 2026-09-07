from pathlib import Path

from app.first_run_setup import ensure_configured


def _example(tmp_path: Path) -> Path:
    example = tmp_path / ".env.example"
    example.write_text(
        "WHISPER_MODEL=small\n"
        "WHISPER_DEVICE=cpu\n"
        "OBSIDIAN_VAULT_PATH=/path/to/your/Obsidian/Vault\n"
        "STATUS_DIR=./status\n"
    )
    return example


def test_noop_when_env_already_exists(tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("OBSIDIAN_VAULT_PATH=./test-vault\n")

    def _input(prompt: str) -> str:
        raise AssertionError("should not prompt when .env already exists")

    ensure_configured(env_path, _example(tmp_path), input_func=_input)

    assert env_path.read_text() == "OBSIDIAN_VAULT_PATH=./test-vault\n"


def test_prompts_and_writes_env_when_missing(tmp_path):
    env_path = tmp_path / ".env"
    vault_dir = tmp_path / "myvault"
    vault_dir.mkdir()
    responses = iter([str(vault_dir)])

    ensure_configured(env_path, _example(tmp_path), input_func=lambda prompt: next(responses))

    written = env_path.read_text()
    assert f"OBSIDIAN_VAULT_PATH={vault_dir}" in written
    assert "WHISPER_MODEL=small" in written
    assert "STATUS_DIR=./status" in written


def test_offers_to_create_missing_vault_dir(tmp_path):
    env_path = tmp_path / ".env"
    vault_dir = tmp_path / "new-vault"
    responses = iter([str(vault_dir), "y"])

    ensure_configured(env_path, _example(tmp_path), input_func=lambda prompt: next(responses))

    assert vault_dir.is_dir()
    assert f"OBSIDIAN_VAULT_PATH={vault_dir}" in env_path.read_text()


def test_reprompts_when_user_declines_to_create_dir(tmp_path):
    env_path = tmp_path / ".env"
    missing_dir = tmp_path / "missing"
    real_dir = tmp_path / "real-vault"
    real_dir.mkdir()
    responses = iter([str(missing_dir), "n", str(real_dir)])

    ensure_configured(env_path, _example(tmp_path), input_func=lambda prompt: next(responses))

    assert not missing_dir.exists()
    assert f"OBSIDIAN_VAULT_PATH={real_dir}" in env_path.read_text()
