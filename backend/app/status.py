from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Settings

_write_lock = threading.Lock()


def _registry_path(settings: Settings) -> Path:
    return settings.status_dir / "registry.json"


def _read_registry(settings: Settings) -> dict[str, dict[str, Any]]:
    path = _registry_path(settings)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _write_registry(registry: dict[str, dict[str, Any]], settings: Settings) -> None:
    settings.status_dir.mkdir(parents=True, exist_ok=True)
    path = _registry_path(settings)
    tmp_file = path.with_suffix(".json.tmp")
    tmp_file.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    tmp_file.replace(path)


def update(video_id: str, settings: Settings, **fields: Any) -> dict[str, Any]:
    if "stage" in fields and "stage_updated_at" not in fields:
        fields = {**fields, "stage_updated_at": datetime.now(timezone.utc).isoformat()}
    with _write_lock:
        registry = _read_registry(settings)
        entry = registry.get(video_id, {"video_id": video_id})
        entry.update(fields)
        registry[video_id] = entry
        _write_registry(registry, settings)
    return entry


def list_jobs(settings: Settings) -> list[dict[str, Any]]:
    registry = _read_registry(settings)
    return sorted(registry.values(), key=lambda job: job.get("created_at", ""), reverse=True)
