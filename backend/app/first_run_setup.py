from __future__ import annotations

from pathlib import Path
from typing import Callable

VAULT_PATH_KEY = "OBSIDIAN_VAULT_PATH"

InputFunc = Callable[[str], str]


def ensure_configured(env_path: Path, example_path: Path, input_func: InputFunc = input) -> None:
    """Create backend/.env on first install by prompting for the Obsidian vault
    path. No-op if env_path already exists — existing installs are untouched."""
    if env_path.exists():
        return

    vault_path = _prompt_for_vault_path(input_func)
    _write_env(env_path, example_path, vault_path)


def _prompt_for_vault_path(input_func: InputFunc) -> Path:
    while True:
        raw = input_func(
            "No .env found — let's set this up.\nEnter the path to your Obsidian vault: "
        )
        candidate = Path(raw.strip()).expanduser()
        if candidate.is_dir():
            return candidate

        create = input_func(f"{candidate} doesn't exist. Create it? [y/N]: ").strip().lower()
        if create == "y":
            candidate.mkdir(parents=True)
            return candidate


def _write_env(env_path: Path, example_path: Path, vault_path: Path) -> None:
    lines = example_path.read_text().splitlines()
    written = [
        f"{VAULT_PATH_KEY}={vault_path}" if line.startswith(f"{VAULT_PATH_KEY}=") else line
        for line in lines
    ]
    env_path.write_text("\n".join(written) + "\n")


if __name__ == "__main__":
    # Run from backend/ (same convention as every other backend command),
    # so .env / .env.example are relative to the current directory.
    ensure_configured(Path(".env"), Path(".env.example"))
