from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Settings, load_settings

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


def _escape_md_cell(text: Any) -> str:
    """Collapse embedded newlines and escape pipes so untrusted text can't
    break out of its table cell or inject extra rows/columns."""
    return " ".join(str(text).split()).replace("|", "\\|")


def _md_link_dest(dest: Any) -> str:
    """Wrap a link destination in angle brackets when it contains characters
    (parens, whitespace) that would otherwise break `[text](dest)` syntax."""
    dest = str(dest)
    if any(ch in dest for ch in " \t\n()<>"):
        return f"<{dest}>"
    return dest


def render_log_table(registry: dict[str, dict[str, Any]]) -> str:
    lines = [
        "| Date | Creator | Video | Status | Synthesized |",
        "|------|---------|-------|--------|--------------|",
    ]
    jobs = sorted(registry.values(), key=lambda job: job.get("created_at", ""), reverse=True)
    for job in jobs:
        date = (job.get("created_at") or "")[:16].replace("T", " ")
        creator = _escape_md_cell(job.get("creator", ""))
        source_url = job.get("source_url", "")
        video_cell = f"[link]({_md_link_dest(source_url)})" if source_url else ""
        stage = job.get("stage", "")
        if stage == "done":
            status_cell = "✅ Done"
        elif stage == "failed":
            raw_error = job.get("error") or "unknown error"
            safe_error = _escape_md_cell(raw_error)[:200]
            status_cell = f"❌ Failed: {safe_error}"
        elif stage == "transcribing":
            status_cell = "⏳ Transcribing"
        elif stage == "downloading":
            status_cell = "⬇️ Downloading"
        elif stage == "queued_for_transcription":
            status_cell = "⏸️ Waiting to transcribe"
        elif stage == "queued":
            status_cell = "🕐 Queued"
        else:
            status_cell = stage or "unknown"
        if job.get("synthesized"):
            recipe_path = job.get("recipe_path", "")
            synth_cell = f"✅ [Recipe]({_md_link_dest(recipe_path)})" if recipe_path else "✅"
        else:
            synth_cell = "—"
        lines.append(f"| {date} | {creator} | {video_cell} | {status_cell} | {synth_cell} |")
    return "\n".join(lines) + "\n"


def _write_log_table(registry: dict[str, dict[str, Any]], settings: Settings) -> None:
    try:
        settings.obsidian_vault_path.mkdir(parents=True, exist_ok=True)
        table_path = settings.obsidian_vault_path / "FoodTok Recipe Log.md"
        table_path.write_text(render_log_table(registry), encoding="utf-8")
    except OSError:
        pass


def update(video_id: str, settings: Settings, **fields: Any) -> dict[str, Any]:
    if "stage" in fields and "stage_updated_at" not in fields:
        fields = {**fields, "stage_updated_at": datetime.now(timezone.utc).isoformat()}
    with _write_lock:
        registry = _read_registry(settings)
        entry = registry.get(video_id, {"video_id": video_id})
        entry.update(fields)
        registry[video_id] = entry
        _write_registry(registry, settings)
        _write_log_table(registry, settings)
    return entry


def list_jobs(settings: Settings) -> list[dict[str, Any]]:
    registry = _read_registry(settings)
    return sorted(registry.values(), key=lambda job: job.get("created_at", ""), reverse=True)


def _validate_recipe_path(recipe_path: str, settings: Settings) -> None:
    """Confine recipe_path to <vault>/recipes/ — it's written by the
    synthesize-recipes skill and rendered as a Markdown link, so an absolute
    path or a `..` escape must never reach the filesystem or the vault log."""
    if Path(recipe_path).is_absolute():
        raise ValueError(f"recipe_path must be relative to the vault: {recipe_path}")
    recipes_root = (settings.obsidian_vault_path / "recipes").resolve()
    candidate = (settings.obsidian_vault_path / recipe_path).resolve()
    if candidate != recipes_root and recipes_root not in candidate.parents:
        raise ValueError(f"recipe_path must be inside {recipes_root}: {recipe_path}")


def mark_synthesized(video_id: str, recipe_path: str, settings: Settings) -> dict[str, Any]:
    _validate_recipe_path(recipe_path, settings)
    return update(video_id, settings, synthesized=True, recipe_path=recipe_path)


def _main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] != "mark_synthesized":
        print("usage: python -m app.status mark_synthesized <video_id> <recipe_path>", file=sys.stderr)
        return 1
    _, video_id, recipe_path = argv
    mark_synthesized(video_id, recipe_path, load_settings())
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
