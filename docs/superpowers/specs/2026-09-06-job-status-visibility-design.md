---
title: Job Status Visibility & Concurrency Control — Design
date: 2026-09-06
status: approved
---

## Overview

The pipeline today is fire-and-forget: the extension gets a badge (✓/✗/=) and nothing else, downloaded video/audio are deleted on success with no trace, and jobs run with no concurrency control. This design adds a persistent status registry that both the extension's popup and an Obsidian log table read from, plus a hard limit on concurrent transcriptions — the likely cause of a machine slowdown noticed during live testing when multiple jobs were submitted close together.

This supersedes two Non-Goals from the original design (`2026-09-05-tiktok-recipe-extractor-design.md`): "No extension-side status list/history UI" and the implicit assumption that no concurrency control was needed.

## Goals

- The extension shows live per-job progress (queued/downloading/transcribing/done/failed) and elapsed/total time, not just a terminal badge
- Every job — including failures — is traceable after the fact via a log table in the Obsidian vault, without keeping video/audio files around
- The log table also reflects whether a job's recipe has actually been synthesized yet, since that's a separate manual step
- Concurrent transcriptions are capped at 1, so a burst of submissions can't load multiple Whisper models into memory at once and bog down the machine

## Non-Goals (this iteration)

- No change to auto-cleanup of video/audio files on success — they're still deleted; the log table is the traceability mechanism, not kept files
- No limit on concurrent downloads — only transcription is CPU-heavy enough to warrant serializing
- No real-time push (SSE/WebSocket) to the popup — polling every ~1.5s while the popup is open is enough for a local single-user tool
- No recovery/sweep for jobs stuck mid-stage after a backend crash — same limitation as today's in-memory `_in_flight` set, now just visible instead of silent
- No pagination or pruning of the registry or the log table — both stay small enough for a personal-use tool

## Architecture & Data Flow

```
Extension popup ──poll GET /jobs (~1.5s)──▶ Backend ──reads──▶ status/registry.json
                                                │
                                                ▼
                                    stage updates during process_job
                                    (queued → downloading → transcribing
                                     → done/failed), semaphore(1) around
                                     the transcribe() call only
                                                │
                                                ▼
                                    status.update() [atomic write] ──▶ regenerates
                                                                        <vault>/TikTok Recipe Log.md

synthesize-recipes skill ──after writing recipe + moving job to done/──▶
    `python -m app.status mark_synthesized <video_id> <recipe_path>`
    (same status.update() + same table regeneration)
```

## Components

### Status Registry (`backend/app/status.py`, new module)

Single JSON file, `backend/status/registry.json`, keyed by `video_id`:

```json
{
  "7123456789": {
    "video_id": "7123456789",
    "source_url": "https://www.tiktok.com/@chef/video/7123456789",
    "creator": "@chef",
    "description": "creamy garlic pasta...",
    "stage": "transcribing",
    "created_at": "2026-09-06T10:00:00Z",
    "stage_updated_at": "2026-09-06T10:01:30Z",
    "error": null,
    "synthesized": false,
    "recipe_path": null
  }
}
```

- `stage` ∈ `queued`, `downloading`, `transcribing`, `done`, `failed`. A job re-enters `queued` between finishing its download and acquiring the transcription semaphore, so the popup accurately shows "waiting for a transcription slot" rather than looking stuck.
- `error` is populated only when `stage == "failed"`, with the exception message.
- `synthesized`/`recipe_path` are independent of `stage` — set later, only by the skill, once a recipe markdown file actually exists.
- `status.update(video_id, **fields)` is the single write path: reads the whole registry, merges the given fields into that job's entry (creating it if new), writes to a temp file, renames over the original (atomic — a crash mid-write can't corrupt the registry), then calls `render_log_table()` to regenerate the vault note. A missing registry file is treated as `{}`, not an error.
- `status.mark_synthesized(video_id, recipe_path)` is a thin wrapper the skill calls via a CLI entry point: `python -m app.status mark_synthesized <video_id> <recipe_path>`.
- Entries are never pruned — same "keep everything" philosophy as `pending/`/`done/`.

### Pipeline Changes (`backend/app/jobs.py`)

- `check_new_job` calls `status.update(video_id, stage="queued", source_url=..., creator=..., description=..., created_at=...)` immediately after reserving the video_id in `_in_flight` — so a job appears in the popup the moment the button is clicked, before the background task even starts.
- `process_job` updates `stage` at each transition: `downloading` before `download_video`, `queued` again after download completes (waiting on the transcription semaphore), `transcribing` once the semaphore is acquired, `done` after `write_pending_job` succeeds.
- On `DownloadError`/`TranscriptionError`, `process_job` now catches, calls `status.update(video_id, stage="failed", error=str(exc))`, and re-raises — `main.py`'s existing error logging in the background-task wrapper is unchanged.
- A module-level `threading.Semaphore(1)` wraps only the `transcribe(...)` call, not the whole pipeline — downloads still run freely in parallel.

### New Endpoint (`backend/app/main.py`)

- `GET /jobs` — returns all registry entries as a JSON array, sorted by `created_at` descending. No auth, no pagination, matching the rest of the backend's local-only posture.

### Vault Log Table

`<OBSIDIAN_VAULT_PATH>/TikTok Recipe Log.md`, fully regenerated (never appended-to) by `render_log_table()` from the current registry contents:

```markdown
| Date | Creator | Video | Status | Synthesized |
|------|---------|-------|--------|--------------|
| 2026-09-06 10:00 | @chef | [link](https://tiktok.com/...) | ✅ Done | ✅ [Recipe](recipes/garlic-pasta.md) |
| 2026-09-06 09:40 | @baker | [link](https://tiktok.com/...) | ❌ Failed: download error | — |
| 2026-09-06 10:05 | @chef2 | [link](https://tiktok.com/...) | ⏳ Transcribing | — |
```

Full regeneration avoids any row-matching/patching logic; the file is small enough that rewriting it on every update is cheap and always consistent with the registry. If the vault path is unreachable, the write is logged and skipped — it never blocks a pipeline stage or the registry update, since the registry (not the table) is the actual source of truth.

### Synthesize-Recipes Skill (`.claude/skills/synthesize-recipes/SKILL.md`)

One new sub-step after writing the recipe markdown and moving the job file to `done/`: run `python -m app.status mark_synthesized <video_id> <relative_recipe_path>`. This is the only place outside the backend that touches the registry, and it goes through the same `status.update()`/`render_log_table()` code path, so there is exactly one place that ever formats the table.

### Extension Popup (`extension/popup.html`, `extension/popup.js`, new)

- `manifest.json` gains `action.default_popup`.
- On open, and every ~1.5s while open, polls `GET http://localhost:5000/jobs` and renders a list, newest first: creator, description snippet, current stage, and elapsed/total time (computed client-side from `created_at`/`stage_updated_at` vs. `Date.now()` — no extra backend field needed).
- Polling stops naturally when the popup closes (its script just stops running).
- The existing toolbar badge (✓/✗/=) is unchanged — it's the at-a-glance signal; the popup is the detail view.

## Data Flow Example

1. Click extension button → `POST /jobs` → `202`, registry gets `stage: "queued"` entry, vault table regenerated.
2. Popup (if open) shows "queued" within ~1.5s.
3. Background task starts: `stage: "downloading"` → download finishes → `stage: "queued"` (waiting on transcription semaphore) → semaphore acquired → `stage: "transcribing"` → `stage: "done"`. Vault table regenerated after each transition.
4. Video/audio deleted (unchanged behavior).
5. Later, user runs `/synthesize-recipes`: recipe written to vault, job moved to `done/`, `mark_synthesized` called → registry entry gets `synthesized: true`, vault table shows the recipe link.

## Error Handling

| Failure | Behavior |
|---|---|
| Download or transcription fails | `stage: "failed"` + `error` message recorded; vault table shows `❌ Failed: <reason>`; existing behavior (video/audio left on disk, no `pending/` file) unchanged |
| Registry file missing or corrupt JSON | Treated as empty registry (`{}`); next `status.update()` recreates it cleanly |
| Vault path unreachable during table regeneration | Logged, skipped; registry write (source of truth for the popup) still succeeds |
| Backend restarts mid-job | Registry entry stays stuck at its last stage (`_in_flight` in-memory set is already lost on restart today — this is now visible in the popup/log instead of silent; no automated recovery, matches existing limitation) |
| Two transcriptions requested concurrently | Second job's stage shows `queued` (waiting on the semaphore) until the first finishes, rather than both running and contending for CPU |

## Testing Strategy

- **`status.py`**: `update()` creates and merges entries correctly; atomic write leaves the original file intact if interrupted before rename; `render_log_table()` covers empty registry, mixed stages, and synthesized vs. not; `mark_synthesized` CLI path sets the right fields.
- **`jobs.py`**: extend existing mocked tests to assert `status.update` is called with the expected stage at each transition; a test with a mocked `transcribe` that records overlap confirms the semaphore actually serializes two concurrent calls.
- **`main.py`**: new test for `GET /jobs` returning registry contents as JSON, sorted newest-first.
- **Extension**: `node --check` on `popup.js`, matching today's static validation of `background.js`; no headless-browser testing added, consistent with the project's manual-click-through approach to extension verification.
- All of the above stay off the network/ffmpeg/real-Whisper, consistent with the existing test suite's constraints.

## Open Items / Future Work

- No stale-job recovery after a backend crash — deferred, same as the pre-existing `_in_flight` limitation.
- No configurability for the transcription concurrency limit (hardcoded to 1) — revisit only if a faster machine or GPU makes serializing feel unnecessarily conservative.
- No pruning/archiving of old registry entries or vault log rows — revisit if the log table grows unwieldy in practice.
