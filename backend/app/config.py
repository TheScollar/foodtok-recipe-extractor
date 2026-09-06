from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    whisper_model: str
    whisper_device: str
    whisper_compute_type: str
    pending_dir: Path
    done_dir: Path
    obsidian_vault_path: Path
    tmp_dir: Path
    status_dir: Path


def load_settings() -> Settings:
    return Settings(
        whisper_model=os.getenv("WHISPER_MODEL", "small"),
        whisper_device=os.getenv("WHISPER_DEVICE", "cpu"),
        whisper_compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"),
        pending_dir=Path(os.getenv("PENDING_DIR", "./pending")),
        done_dir=Path(os.getenv("DONE_DIR", "./done")),
        obsidian_vault_path=Path(os.getenv("OBSIDIAN_VAULT_PATH", "./vault")),
        tmp_dir=Path(os.getenv("TMP_DIR", "./tmp")),
        status_dir=Path(os.getenv("STATUS_DIR", "./status")),
    )
