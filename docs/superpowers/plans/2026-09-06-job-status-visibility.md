# Job Status Visibility & Concurrency Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the extension a live-progress popup, give every job (success or failure) a permanent trace in an Obsidian log table, and cap concurrent transcriptions at 1 to stop Whisper from overloading the machine.

**Architecture:** A new `backend/app/status.py` module keeps one JSON registry (`backend/status/registry.json`) as the single source of truth for job state, written atomically (temp file + rename) under a lock. `jobs.py` updates it at every pipeline stage transition and wraps only the `transcribe()` call in a `threading.Semaphore(1)`. Every registry write regenerates a markdown table in the Obsidian vault. A new `GET /jobs` endpoint serves the registry to a new extension popup, which polls it every ~1.5s while open. The `synthesize-recipes` skill marks a job "synthesized" via a small CLI (`python -m app.status mark_synthesized <video_id> <recipe_path>`) that goes through the exact same update/render code path.

**Tech Stack:** Python (FastAPI backend, unchanged deps), vanilla JS (Manifest V3 popup, no build step).

## Global Constraints

- Backend commands run from `backend/`, inside its venv.
- Backend binds only to `127.0.0.1`, never `0.0.0.0` — no auth, by design.
- Tests never touch the network, real TikTok, ffmpeg, or a real Whisper model.
- Transcription concurrency is hardcoded to `1`, not configurable via `.env`.
- No pagination or pruning of the registry or the vault log table.
- Auto-cleanup of video/audio files on success is unchanged — files are still deleted; the log table is the traceability mechanism.
- Only transcription is concurrency-limited — downloads still run freely in parallel.
- Extension code is vanilla JS, Manifest V3, no build step.

---

## File Structure

**New:**
- `backend/app/status.py` — the status registry: atomic read/update/list, vault table rendering, `mark_synthesized`, and a `python -m app.status mark_synthesized <video_id> <recipe_path>` CLI entry point.
- `backend/tests/test_status.py` — unit tests for the above.
- `extension/popup.html` — popup markup (job list container).
- `extension/popup.js` — polls `GET /jobs` every ~1.5s while the popup is open and renders the list.

**Modified:**
- `backend/app/config.py` — add `status_dir: Path` (env `STATUS_DIR`, default `./status`).
- `backend/tests/test_config.py` — cover the new setting.
- `backend/app/jobs.py` — `check_new_job` takes the full `JobRequest` (not just a URL) and writes the initial `queued` status; `process_job` writes a status update at every stage and serializes `transcribe()` behind a module-level `threading.Semaphore(1)`.
- `backend/tests/test_jobs.py` — update call sites for the `check_new_job` signature change; add stage-transition and semaphore-serialization coverage.
- `backend/app/main.py` — `check_new_job(request, settings)` call site; new `GET /jobs` endpoint.
- `backend/tests/test_main.py` — cover `GET /jobs`.
- `extension/manifest.json` — add `action.default_popup`.
- `backend/.env.example` — add `STATUS_DIR=./status`.
- `.gitignore` — ignore `status/`.
- `.claude/skills/synthesize-recipes/SKILL.md` — add the `mark_synthesized` CLI call as a step after moving a job to `done/`.

---

### Task 1: Config — add `status_dir`

**Files:**
- Modify: `backend/app/config.py`
- Modify: `backend/tests/test_config.py`
- Modify: `backend/.env.example`
- Modify: `.gitignore`

**Interfaces:**
- Produces: `Settings.status_dir: Path` — consumed by `status.py` (Task 2) and `jobs.py` (Task 5+).

- [ ] **Step 1: Write the failing test**

Edit `backend/tests/test_config.py`, adding `"STATUS_DIR"` to the cleared-env list and an assertion in `test_defaults`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`, venv active): `pytest tests/test_config.py -v`
Expected: FAIL — `AttributeError: 'Settings' object has no attribute 'status_dir'`

- [ ] **Step 3: Implement**

Replace `backend/app/config.py` with:

```python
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
```

Add a line to `backend/.env.example` (after `TMP_DIR=./tmp`):

```
STATUS_DIR=./status
```

Add a line to `.gitignore` (alongside the existing `pending/`, `done/`, `tmp/`, `vault/` entries):

```
status/
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_config.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/config.py backend/tests/test_config.py backend/.env.example .gitignore
git commit -m "Add status_dir setting for the job status registry

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 2: Status registry core — read/update/list

**Files:**
- Create: `backend/app/status.py`
- Create: `backend/tests/test_status.py`

**Interfaces:**
- Consumes: `Settings.status_dir` (Task 1), `Settings.obsidian_vault_path` (existing).
- Produces: `update(video_id: str, settings: Settings, **fields) -> dict[str, Any]`, `list_jobs(settings: Settings) -> list[dict[str, Any]]`, `_read_registry(settings: Settings) -> dict[str, dict[str, Any]]` — consumed by `jobs.py` (Task 5+) and `main.py` (Task 7).

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_status.py`:

```python
import json
from pathlib import Path

import pytest

from app import status
from app.config import Settings


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        whisper_model="small",
        whisper_device="cpu",
        whisper_compute_type="int8",
        pending_dir=tmp_path / "pending",
        done_dir=tmp_path / "done",
        obsidian_vault_path=tmp_path / "vault",
        tmp_dir=tmp_path / "tmp",
        status_dir=tmp_path / "status",
    )


def test_read_registry_returns_empty_dict_when_missing(tmp_path):
    assert status._read_registry(_settings(tmp_path)) == {}


def test_update_creates_new_entry(tmp_path):
    settings = _settings(tmp_path)

    entry = status.update("12345", settings, stage="queued", creator="@chef")

    assert entry["video_id"] == "12345"
    assert entry["stage"] == "queued"
    assert entry["creator"] == "@chef"
    saved = json.loads((settings.status_dir / "registry.json").read_text())
    assert saved["12345"]["stage"] == "queued"


def test_update_merges_fields_into_existing_entry(tmp_path):
    settings = _settings(tmp_path)
    status.update("12345", settings, stage="queued", creator="@chef")

    entry = status.update("12345", settings, stage="downloading")

    assert entry["stage"] == "downloading"
    assert entry["creator"] == "@chef"


def test_update_sets_stage_updated_at_when_stage_given(tmp_path):
    entry = status.update("1", _settings(tmp_path), stage="queued")
    assert "stage_updated_at" in entry


def test_update_survives_write_failure_without_corrupting_registry(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    status.update("12345", settings, stage="queued")

    def _boom(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(status.Path, "write_text", _boom)

    with pytest.raises(OSError):
        status.update("12345", settings, stage="downloading")

    saved = json.loads((settings.status_dir / "registry.json").read_text())
    assert saved["12345"]["stage"] == "queued"


def test_list_jobs_sorted_newest_first(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="queued", created_at="2026-09-06T10:00:00Z")
    status.update("2", settings, stage="queued", created_at="2026-09-06T10:05:00Z")

    jobs = status.list_jobs(settings)

    assert [job["video_id"] for job in jobs] == ["2", "1"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_status.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.status'`

- [ ] **Step 3: Implement**

Create `backend/app/status.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_status.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/status.py backend/tests/test_status.py
git commit -m "Add status registry core: atomic update/list

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 3: Vault log table

**Files:**
- Modify: `backend/app/status.py`
- Modify: `backend/tests/test_status.py`

**Interfaces:**
- Consumes: registry dict shape from Task 2 (`video_id`, `stage`, `creator`, `source_url`, `created_at`, `error`, `synthesized`, `recipe_path`).
- Produces: `render_log_table(registry: dict[str, dict[str, Any]]) -> str` — consumed by `_write_log_table` (private, called from `update()`).

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_status.py`:

```python
def test_render_log_table_empty_registry():
    table = status.render_log_table({})
    lines = table.splitlines()
    assert lines[0].startswith("| Date |")
    assert len(lines) == 2


def test_render_log_table_shows_done_failed_and_synthesized():
    registry = {
        "1": {
            "video_id": "1", "creator": "@chef", "source_url": "https://tiktok.com/@chef/video/1",
            "stage": "done", "created_at": "2026-09-06T10:00:00Z",
            "synthesized": True, "recipe_path": "recipes/pasta.md",
        },
        "2": {
            "video_id": "2", "creator": "@baker", "source_url": "https://tiktok.com/@baker/video/2",
            "stage": "failed", "created_at": "2026-09-06T09:40:00Z", "error": "download error",
            "synthesized": False,
        },
    }

    table = status.render_log_table(registry)

    assert "✅ Done" in table
    assert "[Recipe](recipes/pasta.md)" in table
    assert "❌ Failed: download error" in table
    assert "@baker" in table


def test_update_writes_log_table_to_vault(tmp_path):
    settings = _settings(tmp_path)

    status.update("1", settings, stage="queued", creator="@chef", source_url="https://tiktok.com/@chef/video/1")

    table_path = settings.obsidian_vault_path / "TikTok Recipe Log.md"
    assert table_path.exists()
    assert "@chef" in table_path.read_text()


def test_write_log_table_swallows_oserror(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(
        status, "render_log_table", lambda registry: (_ for _ in ()).throw(OSError("boom"))
    )

    status._write_log_table({}, settings)  # must not raise
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_status.py -v`
Expected: FAIL — `AttributeError: module 'app.status' has no attribute 'render_log_table'`

- [ ] **Step 3: Implement**

In `backend/app/status.py`, add after `_write_registry`:

```python
def render_log_table(registry: dict[str, dict[str, Any]]) -> str:
    lines = [
        "| Date | Creator | Video | Status | Synthesized |",
        "|------|---------|-------|--------|--------------|",
    ]
    jobs = sorted(registry.values(), key=lambda job: job.get("created_at", ""), reverse=True)
    for job in jobs:
        date = (job.get("created_at") or "")[:16].replace("T", " ")
        creator = job.get("creator", "")
        source_url = job.get("source_url", "")
        video_cell = f"[link]({source_url})" if source_url else ""
        stage = job.get("stage", "")
        if stage == "done":
            status_cell = "✅ Done"
        elif stage == "failed":
            status_cell = f"❌ Failed: {job.get('error', 'unknown error')}"
        elif stage == "transcribing":
            status_cell = "⏳ Transcribing"
        elif stage == "downloading":
            status_cell = "⬇️ Downloading"
        elif stage == "queued":
            status_cell = "🕐 Queued"
        else:
            status_cell = stage or "unknown"
        if job.get("synthesized"):
            recipe_path = job.get("recipe_path", "")
            synth_cell = f"✅ [Recipe]({recipe_path})" if recipe_path else "✅"
        else:
            synth_cell = "—"
        lines.append(f"| {date} | {creator} | {video_cell} | {status_cell} | {synth_cell} |")
    return "\n".join(lines) + "\n"


def _write_log_table(registry: dict[str, dict[str, Any]], settings: Settings) -> None:
    try:
        settings.obsidian_vault_path.mkdir(parents=True, exist_ok=True)
        table_path = settings.obsidian_vault_path / "TikTok Recipe Log.md"
        table_path.write_text(render_log_table(registry), encoding="utf-8")
    except OSError:
        pass
```

Then update `update()` to call it — replace:

```python
        _write_registry(registry, settings)
    return entry
```

with:

```python
        _write_registry(registry, settings)
    _write_log_table(registry, settings)
    return entry
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_status.py -v`
Expected: PASS (10 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/status.py backend/tests/test_status.py
git commit -m "Regenerate an Obsidian vault log table on every status update

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 4: `mark_synthesized` + CLI entry point

**Files:**
- Modify: `backend/app/status.py`
- Modify: `backend/tests/test_status.py`

**Interfaces:**
- Consumes: `update()` (Task 2), `load_settings()` (existing, `app.config`).
- Produces: `mark_synthesized(video_id: str, recipe_path: str, settings: Settings) -> dict[str, Any]`, `_main(argv: list[str]) -> int` — invoked by the `synthesize-recipes` skill (Task 9) as `python -m app.status mark_synthesized <video_id> <recipe_path>`.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_status.py`:

```python
def test_mark_synthesized_sets_fields(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="done")

    entry = status.mark_synthesized("1", "recipes/pasta.md", settings)

    assert entry["synthesized"] is True
    assert entry["recipe_path"] == "recipes/pasta.md"


def test_main_requires_mark_synthesized_command(capsys):
    exit_code = status._main(["bogus"])
    assert exit_code == 1
    assert "usage" in capsys.readouterr().err


def test_main_invokes_mark_synthesized(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(status, "load_settings", lambda: settings)

    exit_code = status._main(["mark_synthesized", "1", "recipes/pasta.md"])

    assert exit_code == 0
    assert status._read_registry(settings)["1"]["recipe_path"] == "recipes/pasta.md"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_status.py -v`
Expected: FAIL — `AttributeError: module 'app.status' has no attribute 'mark_synthesized'`

- [ ] **Step 3: Implement**

In `backend/app/status.py`, change the import line:

```python
from .config import Settings
```

to:

```python
from .config import Settings, load_settings
```

Add `import sys` to the top-level imports. Then add at the end of the file:

```python
def mark_synthesized(video_id: str, recipe_path: str, settings: Settings) -> dict[str, Any]:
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_status.py -v`
Expected: PASS (13 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/status.py backend/tests/test_status.py
git commit -m "Add mark_synthesized CLI entry point for the synthesis skill

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 5: Wire `queued` status into `check_new_job`

**Files:**
- Modify: `backend/app/jobs.py`
- Modify: `backend/app/main.py`
- Modify: `backend/tests/test_jobs.py`

**Interfaces:**
- Consumes: `status.update()` (Task 2).
- Produces: `check_new_job(request: JobRequest, settings: Settings) -> str` — **signature change** from `check_new_job(url: str, settings: Settings)`. `main.py`'s call site and every direct caller in tests must pass the `JobRequest`, not a bare URL string.

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_jobs.py`, add `status_dir=tmp_path / "status"` to the shared `_settings()` helper:

```python
def _settings(tmp_path: Path) -> Settings:
    return Settings(
        whisper_model="small",
        whisper_device="cpu",
        whisper_compute_type="int8",
        pending_dir=tmp_path / "pending",
        done_dir=tmp_path / "done",
        obsidian_vault_path=tmp_path / "vault",
        tmp_dir=tmp_path / "tmp",
        status_dir=tmp_path / "status",
    )
```

Update the three existing tests that call `check_new_job` to pass a `JobRequest`:

```python
def test_check_new_job_returns_video_id(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")

    assert check_new_job(request, settings) == "12345"


def test_check_new_job_raises_when_already_queued(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    settings.pending_dir.mkdir(parents=True)
    (settings.pending_dir / "12345.json").write_text("{}")
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")

    with pytest.raises(JobAlreadyExists):
        check_new_job(request, settings)


def test_check_new_job_raises_when_in_flight(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "55555")
    jobs_module._in_flight.add("55555")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/55555", description="d", creator="@chef")

    with pytest.raises(JobAlreadyExists):
        check_new_job(request, settings)
```

Add a new test:

```python
def test_check_new_job_writes_queued_status(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="pasta", creator="@chef")

    check_new_job(request, settings)

    jobs = jobs_module.status.list_jobs(settings)
    assert jobs[0]["video_id"] == "12345"
    assert jobs[0]["stage"] == "queued"
    assert jobs[0]["creator"] == "@chef"
    assert jobs[0]["description"] == "pasta"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs.py -v`
Expected: FAIL — `TypeError: check_new_job() takes 2 positional arguments but ...` on the updated tests, and `AttributeError` on the new one.

- [ ] **Step 3: Implement**

In `backend/app/jobs.py`, add the import:

```python
from . import status
```

Replace `check_new_job`:

```python
def check_new_job(request: JobRequest, settings: Settings) -> str:
    video_id = fetch_video_id(request.url)
    if job_exists(video_id, settings) or video_id in _in_flight:
        raise JobAlreadyExists(video_id)
    _in_flight.add(video_id)
    status.update(
        video_id,
        settings,
        stage="queued",
        source_url=request.url,
        creator=request.creator,
        description=request.description,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    return video_id
```

In `backend/app/main.py`, change the call site inside `create_job`:

```python
        video_id = check_new_job(request.url, settings)
```

to:

```python
        video_id = check_new_job(request, settings)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: PASS — full suite green (this also re-runs `test_main.py`, whose `check_new_job` mocks aren't signature-sensitive and need no changes).

- [ ] **Step 5: Commit**

```bash
git add backend/app/jobs.py backend/app/main.py backend/tests/test_jobs.py
git commit -m "Record a queued status entry as soon as a job is accepted

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 6: `process_job` — stage transitions + transcription semaphore

**Files:**
- Modify: `backend/app/jobs.py`
- Modify: `backend/tests/test_jobs.py`

**Interfaces:**
- Consumes: `status.update()` (Task 2).
- Produces: module-level `_transcription_semaphore: threading.Semaphore` in `jobs.py` (size 1, internal, no external consumers). `process_job`'s external signature and return type (`Path`) are unchanged; behavior changes internally.

- [ ] **Step 1: Write the failing tests**

Add `import threading` and `import time` to the top-level imports of `backend/tests/test_jobs.py`, then append:

```python
def test_process_job_updates_status_stages_in_order(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")
    video_path = settings.tmp_dir / "12345" / "12345.mp4"
    video_path.parent.mkdir(parents=True)
    video_path.write_bytes(b"video")
    audio_path = video_path.with_suffix(".wav")
    audio_path.write_bytes(b"audio")

    monkeypatch.setattr(jobs_module, "download_video", lambda url, video_id, tmp_dir: video_path)
    monkeypatch.setattr(jobs_module, "extract_audio", lambda path: audio_path)
    monkeypatch.setattr(jobs_module, "transcribe", lambda path, model, device, compute: "transcript")

    stages = []

    def _fake_update(video_id, settings, **fields):
        if "stage" in fields:
            stages.append(fields["stage"])
        return fields

    monkeypatch.setattr(jobs_module.status, "update", _fake_update)

    process_job("12345", request, settings)

    assert stages == ["downloading", "queued", "transcribing", "done"]


def test_process_job_marks_status_failed_on_download_error(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")

    def _raise(url, video_id, tmp_dir):
        raise DownloadError("boom")

    monkeypatch.setattr(jobs_module, "download_video", _raise)

    calls = []

    def _fake_update(video_id, settings, **fields):
        calls.append(fields)
        return fields

    monkeypatch.setattr(jobs_module.status, "update", _fake_update)

    with pytest.raises(DownloadError):
        process_job("12345", request, settings)

    assert calls[-1] == {"stage": "failed", "error": "boom"}


def test_transcription_semaphore_serializes_concurrent_jobs(monkeypatch, tmp_path):
    settings = _settings(tmp_path)

    def _fake_download(url, video_id, tmp_dir):
        path = tmp_dir / video_id / f"{video_id}.mp4"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"video")
        return path

    def _fake_extract_audio(video_path):
        audio_path = video_path.with_suffix(".wav")
        audio_path.write_bytes(b"audio")
        return audio_path

    active = {"count": 0, "overlap": False}
    active_lock = threading.Lock()

    def _fake_transcribe(path, model, device, compute):
        with active_lock:
            active["count"] += 1
            if active["count"] > 1:
                active["overlap"] = True
        time.sleep(0.05)
        with active_lock:
            active["count"] -= 1
        return "transcript"

    monkeypatch.setattr(jobs_module, "download_video", _fake_download)
    monkeypatch.setattr(jobs_module, "extract_audio", _fake_extract_audio)
    monkeypatch.setattr(jobs_module, "transcribe", _fake_transcribe)

    def _run(video_id):
        request = JobRequest(
            url=f"https://www.tiktok.com/@chef/video/{video_id}", description="d", creator="@chef"
        )
        process_job(video_id, request, settings)

    threads = [threading.Thread(target=_run, args=(vid,)) for vid in ("111", "222")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    assert active["overlap"] is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jobs.py -v`
Expected: FAIL — `assert stages == [...]` mismatch on the first new test (actual `stages` will be empty), and `NameError: name '_transcription_semaphore' is not defined` on the third (since `process_job` doesn't reference it yet).

- [ ] **Step 3: Implement**

In `backend/app/jobs.py`, update the imports and add the module-level semaphore:

```python
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import status
from .config import Settings
from .downloader import DownloadError, download_video, fetch_video_id
from .transcriber import TranscriptionError, extract_audio, transcribe

_in_flight: set[str] = set()
_transcription_semaphore = threading.Semaphore(1)
```

Replace `process_job`:

```python
def process_job(video_id: str, request: JobRequest, settings: Settings) -> Path:
    try:
        try:
            status.update(
                video_id, settings, stage="downloading",
                creator=request.creator, description=request.description,
            )
            video_path = download_video(request.url, video_id, settings.tmp_dir)
            status.update(video_id, settings, stage="queued")
            audio_path = extract_audio(video_path)
            with _transcription_semaphore:
                status.update(video_id, settings, stage="transcribing")
                transcript = transcribe(
                    audio_path, settings.whisper_model, settings.whisper_device, settings.whisper_compute_type
                )
            job_path = write_pending_job(video_id, request, transcript, settings)
            status.update(video_id, settings, stage="done")
            video_path.unlink(missing_ok=True)
            audio_path.unlink(missing_ok=True)
            return job_path
        except (DownloadError, TranscriptionError) as exc:
            status.update(video_id, settings, stage="failed", error=str(exc))
            raise
    finally:
        _in_flight.discard(video_id)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/ -v`
Expected: PASS — full suite green (the semaphore test may take ~0.1s longer due to the `sleep(0.05)` in the fake transcribe).

- [ ] **Step 5: Commit**

```bash
git add backend/app/jobs.py backend/tests/test_jobs.py
git commit -m "Record status at every process_job stage; serialize transcription

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 7: `GET /jobs` endpoint

**Files:**
- Modify: `backend/app/main.py`
- Modify: `backend/tests/test_main.py`

**Interfaces:**
- Consumes: `status.list_jobs(settings)` (Task 2).
- Produces: `GET /jobs` → `200` with a JSON array of registry entries, newest `created_at` first.

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_main.py`:

```python
def test_list_jobs_returns_status_registry_entries(monkeypatch):
    fake_jobs = [
        {"video_id": "2", "stage": "done", "created_at": "2026-09-06T10:05:00Z"},
        {"video_id": "1", "stage": "queued", "created_at": "2026-09-06T10:00:00Z"},
    ]
    monkeypatch.setattr(main_module.status, "list_jobs", lambda settings: fake_jobs)

    response = _client().get("/jobs")

    assert response.status_code == 200
    assert response.json() == fake_jobs
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_main.py -v`
Expected: FAIL — `AttributeError: module 'app.main' has no attribute 'status'`

- [ ] **Step 3: Implement**

In `backend/app/main.py`, add the import:

```python
from . import status
```

Add the endpoint after `create_job`:

```python
@app.get("/jobs")
def list_jobs():
    return status.list_jobs(settings)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/ -v`
Expected: PASS — full suite green.

- [ ] **Step 5: Commit**

```bash
git add backend/app/main.py backend/tests/test_main.py
git commit -m "Add GET /jobs endpoint serving the status registry

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 8: Extension popup

**Files:**
- Create: `extension/popup.html`
- Create: `extension/popup.js`
- Modify: `extension/manifest.json`

**Interfaces:**
- Consumes: `GET http://localhost:5000/jobs` (Task 7) — expects an array of `{video_id, creator, description, stage, created_at, stage_updated_at, error, synthesized, recipe_path}`.

- [ ] **Step 1: Write the popup markup**

Create `extension/popup.html`:

```html
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>TikTok Recipe Extractor</title>
<style>
  body { font-family: system-ui, sans-serif; width: 320px; margin: 0; padding: 8px; font-size: 13px; }
  h1 { font-size: 13px; margin: 0 0 8px; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { padding: 6px 0; border-bottom: 1px solid #ddd; }
  li:last-child { border-bottom: none; }
  .creator { font-weight: 600; }
  .desc { color: #666; display: block; }
  .stage { display: block; margin-top: 2px; }
  .empty { color: #888; }
</style>
</head>
<body>
  <h1>Recent Jobs</h1>
  <ul id="jobs"><li class="empty">Loading…</li></ul>
  <script src="popup.js"></script>
</body>
</html>
```

- [ ] **Step 2: Write the polling/rendering script**

Create `extension/popup.js`:

```javascript
const JOBS_URL = "http://localhost:5000/jobs";
const POLL_INTERVAL_MS = 1500;

const STAGE_LABELS = {
  queued: "🕐 Queued",
  downloading: "⬇️ Downloading",
  transcribing: "⏳ Transcribing",
  done: "✅ Done",
  failed: "❌ Failed",
};

function formatElapsed(fromIso) {
  if (!fromIso) return "";
  const seconds = Math.max(0, Math.round((Date.now() - new Date(fromIso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${seconds % 60}s`;
}

function renderJob(job) {
  const li = document.createElement("li");
  const stageLabel = STAGE_LABELS[job.stage] || job.stage || "unknown";
  const timing =
    job.stage === "done" || job.stage === "failed"
      ? `took ${formatElapsed(job.created_at)}`
      : `started ${formatElapsed(job.stage_updated_at || job.created_at)} ago`;
  const errorText = job.stage === "failed" && job.error ? ` — ${job.error}` : "";
  const synthNote =
    job.stage === "done" ? (job.synthesized ? " · synthesized" : " · not yet synthesized") : "";

  const creatorEl = document.createElement("span");
  creatorEl.className = "creator";
  creatorEl.textContent = job.creator || "unknown";

  const descEl = document.createElement("span");
  descEl.className = "desc";
  descEl.textContent = (job.description || "").slice(0, 60);

  const stageEl = document.createElement("span");
  stageEl.className = "stage";
  stageEl.textContent = `${stageLabel}${errorText} (${timing})${synthNote}`;

  li.append(creatorEl, descEl, stageEl);
  return li;
}

async function refresh() {
  const list = document.getElementById("jobs");
  try {
    const response = await fetch(JOBS_URL);
    if (!response.ok) throw new Error(`backend responded ${response.status}`);
    const jobs = await response.json();
    list.innerHTML = "";
    if (jobs.length === 0) {
      const li = document.createElement("li");
      li.className = "empty";
      li.textContent = "No jobs yet.";
      list.appendChild(li);
      return;
    }
    for (const job of jobs) {
      list.appendChild(renderJob(job));
    }
  } catch (err) {
    list.innerHTML = "";
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "Backend not reachable.";
    list.appendChild(li);
  }
}

refresh();
setInterval(refresh, POLL_INTERVAL_MS);
```

Note: elements are built with `textContent`/`createElement` rather than `innerHTML` for job data, since `creator`/`description` come from an untrusted external source (scraped TikTok page text relayed through the backend) — this avoids any HTML injection from a crafted video description.

- [ ] **Step 3: Wire the popup into the manifest**

In `extension/manifest.json`, change:

```json
  "action": { "default_title": "Extract Recipe" }
```

to:

```json
  "action": { "default_title": "Extract Recipe", "default_popup": "popup.html" }
```

- [ ] **Step 4: Validate**

Run (from the repo root):

```bash
node --check extension/popup.js
node -e "JSON.parse(require('fs').readFileSync('extension/manifest.json', 'utf8'))"
```

Expected: both commands exit with no output/error.

Then reload the extension in Chrome (`chrome://extensions` → reload) and click the toolbar icon on any page to confirm the popup opens and shows either job data or "Backend not reachable." (if the backend isn't running).

- [ ] **Step 5: Commit**

```bash
git add extension/popup.html extension/popup.js extension/manifest.json
git commit -m "Add extension popup showing live job status

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 9: Skill integration — mark jobs synthesized

**Files:**
- Modify: `.claude/skills/synthesize-recipes/SKILL.md`

**Interfaces:**
- Consumes: `python -m app.status mark_synthesized <video_id> <recipe_path>` (Task 4), run from `backend/` inside its venv.

- [ ] **Step 1: Edit the skill**

In `.claude/skills/synthesize-recipes/SKILL.md`, the step list under `## Steps` currently ends with:

```
   e. Derive a filename slug from `name` (lowercase, spaces to hyphens, strip punctuation), and write the markdown to `<vault>/recipes/<slug>.md`. If a file with that slug already exists, append `-<video_id>` to disambiguate rather than overwriting.
   f. Move the job file from `pending/<video_id>.json` to `done/<video_id>.json`.
```

Change it to:

```
   e. Derive a filename slug from `name` (lowercase, spaces to hyphens, strip punctuation), and write the markdown to `<vault>/recipes/<slug>.md`. If a file with that slug already exists, append `-<video_id>` to disambiguate rather than overwriting.
   f. Move the job file from `pending/<video_id>.json` to `done/<video_id>.json`.
   g. From `backend/`, inside its venv, run `python -m app.status mark_synthesized <video_id> recipes/<slug>.md` (use the exact relative path written in step e, relative to the vault root) — this marks the job synthesized in the status registry and refreshes the `TikTok Recipe Log.md` table in the vault with a link to the recipe.
```

Also update the closing "Notes for this skill" bullet about paths to mention the registry command:

Find:

```
- `pending/`, `done/`, and the vault's `recipes/` folder paths come from the backend's configured directories (see `backend/.env`). Ask the user for these paths if they aren't obvious from the project.
```

Replace with:

```
- `pending/`, `done/`, and the vault's `recipes/` folder paths come from the backend's configured directories (see `backend/.env`). Ask the user for these paths if they aren't obvious from the project.
- Step g's `mark_synthesized` command must be run from `backend/` with its venv active (same as any other backend command) — it imports `app.status`, which isn't on the path otherwise.
```

- [ ] **Step 2: Verify manually**

There's no automated test for a prose skill file. Verify by reading the edited file back and confirming:
1. Step `g` appears after step `f` and before the closing numbered step 3.
2. The command shown matches exactly: `python -m app.status mark_synthesized <video_id> recipes/<slug>.md`.

- [ ] **Step 3: Commit**

```bash
git add .claude/skills/synthesize-recipes/SKILL.md
git commit -m "Mark jobs synthesized in the status registry from the skill

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

## Manual End-to-End Verification (after all tasks)

Not a substitute for the automated tests above — this is the live-pipeline check the project's tests deliberately don't cover (no network/ffmpeg/Whisper in CI).

1. `cd backend`, activate the venv, `uvicorn app.main:app --host 127.0.0.1 --port 5000`.
2. Load `extension/` unpacked in Chrome, click it on a real TikTok video page.
3. Open the extension popup immediately — confirm it shows `queued` then `downloading` then `transcribing` (or `queued` again briefly if a transcription is already in flight) then `done`, with elapsed time updating roughly every 1.5s.
4. Click the extension on a second TikTok video while the first is still transcribing — confirm the second job's popup entry shows `queued` (not `transcribing`) until the first finishes.
5. Check `backend/status/registry.json` — confirm both jobs have full entries with `stage: "done"`.
6. Check `<vault>/TikTok Recipe Log.md` — confirm both rows appear with `✅ Done` and `Synthesized: —`.
7. Run `/synthesize-recipes` — confirm both jobs' rows in `done/` and the vault table updates to show `✅ [Recipe](recipes/<slug>.md)` in the Synthesized column.
8. Submit a URL that will fail (e.g., a deleted/private video) — confirm the popup shows `❌ Failed: <reason>` and the vault table shows the same.
