# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A local pipeline that turns a TikTok recipe video into an original, structured recipe: a browser extension queues the video, a local backend downloads/transcribes it, and a manually-run Claude Code skill synthesizes the final recipe as markdown. No cloud LLM API, no database — recipe synthesis runs on the user's own Claude subscription via the skill, not a metered API call.

Design spec: `docs/superpowers/specs/2026-09-05-tiktok-recipe-extractor-design.md`
Implementation plan (historical record of how it was built): `docs/superpowers/plans/2026-09-05-tiktok-recipe-extractor.md`

## Commands

All backend commands run from `backend/`, inside its venv.

```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash
# source .venv/bin/activate     # macOS
pip install -r requirements.txt
```

**If ffmpeg was just installed, open a fresh terminal first** — an already-open shell won't see the updated PATH until restarted, even though the install succeeded. This is a real, previously-hit failure mode, not a hypothetical. Windows: download from ffmpeg.org and add to PATH; macOS: `brew install ffmpeg`.

Run the backend:
```bash
uvicorn app.main:app --host 127.0.0.1 --port 5000
```
Always `127.0.0.1`, never `0.0.0.0` — there's no auth, by design, on the assumption only this machine can reach it.

`start-server.bat`/`start-server.sh` and `stop-server.bat`/`stop-server.sh` wrap the above (venv activation, `uvicorn` launch, killing whatever's listening on port 5000) for Windows and macOS respectively — same behavior, OS-appropriate mechanism (`netstat`+`taskkill` vs `lsof`+`kill`). On first run (no `backend/.env` yet), `start-server.*` also prompts for the Obsidian vault path and writes `.env` — see `app/first_run_setup.py`; existing `.env` files are left untouched.

Run all tests:
```bash
pytest
```

Run a single test:
```bash
pytest tests/test_jobs.py::test_check_new_job_raises_when_already_queued -v
```

Tests never touch the network, real TikTok, ffmpeg, or a real Whisper model — `yt_dlp.YoutubeDL`, `subprocess.run`, and `WhisperModel` are all monkeypatched. Live pipeline verification is manual:
```bash
curl -X POST http://127.0.0.1:5000/jobs -H "Content-Type: application/json" \
  -d '{"url": "https://www.tiktok.com/@<creator>/video/<id>", "description": "...", "creator": "@<creator>"}'
```
or by loading `extension/` unpacked in Chrome (`chrome://extensions` → Developer mode → Load unpacked) and clicking it on a real TikTok video page.

Validate extension files without a browser:
```bash
node --check extension/popup.js
node -e "JSON.parse(require('fs').readFileSync('extension/manifest.json', 'utf8'))"
```

## Architecture

Four backend modules form a strict one-directional dependency chain, each a black box to the one above it — this is what keeps `jobs.py`'s tests fast (they mock `downloader`/`transcriber` entirely rather than re-testing their internals):

```
config.py  →  downloader.py, transcriber.py  →  jobs.py  →  main.py
```

- **`config.py`**: `Settings` (frozen dataclass) + `load_settings()`. Reads env vars via `python-dotenv` (`.env` in `backend/`, auto-loaded — see `.env.example`).
- **`downloader.py`**: `fetch_video_id(url)` and `download_video(url, video_id, tmp_dir)`, both routed through a shared `_run_with_tiktok_retry` helper (up to 3 attempts with 2s delay for TikTok URLs on known transient bot-detection error text; 1 attempt otherwise). `fetch_video_id` rejects any id yt-dlp returns that isn't purely numeric (TikTok's actual format) before it can reach a path join downstream. Raises `DownloadError`.
- **`transcriber.py`**: `extract_audio(video_path)` (ffmpeg → mono WAV @ 16kHz, cached) and `transcribe(...)` (`faster-whisper`, model instances cached by `(model_size, device, compute_type)`). Raises `TranscriptionError`; both ffmpeg and Whisper failures are wrapped into it (not left as raw `OSError`/library exceptions) so `main.py`'s error handling actually catches them.
- **`jobs.py`**: orchestrates the above into `process_job`. `check_new_job` validates a new submission isn't a duplicate two ways — existing `pending/<id>.json` or `done/<id>.json` file, **and** a module-level `_in_flight` set (a real race exists: `pending/<id>.json` isn't written until download+transcribe fully finish, which can take minutes, so file checks alone don't catch a second click mid-processing). The existing-file check, the `_in_flight` membership check, and the `_in_flight.add()` all happen under one `_in_flight_lock` so two concurrent requests for the same video can't both pass the check before either reserves it. Raises `JobAlreadyExists`.
- **`main.py`**: the HTTP surface — `POST /jobs`, `GET /jobs`, `GET /shutdown-token`, and `POST /shutdown`. `POST /jobs` validates payload (non-empty fields with max-length caps, TikTok hostname via a pydantic field validator) synchronously, then backgrounds `process_job` and returns `202` immediately. `DownloadError`→`422`, `JobAlreadyExists`→`409`; background-task failures are caught broadly (not just `DownloadError`/`TranscriptionError`) and logged, with a best-effort `status.update(..., stage="failed")` so an unexpected exception (e.g. a file-write error) still leaves the job in a terminal state instead of stuck mid-pipeline forever — the response has already gone out either way, so nothing is returned to the client. `POST /shutdown` requires a per-process random token (`_SHUTDOWN_TOKEN`, generated at startup) via the `X-Shutdown-Token` header, rejecting a missing/wrong one with `403`; `GET /shutdown-token` hands that token to callers who can read the response (see extension note below) — this closes a cross-site request forgery hole where any webpage could otherwise POST to `http://localhost:5000/shutdown` blind. Once authorized, it returns `{"status": "stopping"}` immediately, then kills the process (`os._exit(0)`) from a short-delayed background thread so the response reaches the client first — no check for in-flight jobs; a job mid-download/transcription at that moment dies exactly as it would if you closed the terminal window.

State is files only — `pending/`, `done/`, `tmp/<video_id>/` — no database, no job queue. Cleanup (deleting video/audio) happens only after full pipeline success; a failure at any stage leaves files on disk for inspection.

**`extension/`** (Manifest V3, vanilla JS, no build step): scrapes the video URL and description from the DOM, but derives the **creator handle from the URL path** (`/@<handle>/video/<id>`), not the DOM — a live test found TikTok's markup for creator unreliable on single-video pages, breaking every real click until fixed. Clicking the toolbar icon opens a popup (`popup.html`/`popup.js`) with a "Queue this video" button (does the same scrape+POST as before, plus badge feedback ✓/✗/= for success/failure/already-queued), a "Stop backend" button (fetches `GET /shutdown-token` for the current token, then sends it as the `X-Shutdown-Token` header on `POST /shutdown`; no confirmation — treats both success and a connection-reset error as "stopped", since the process dying mid-response is the expected outcome, not a failure), and a live list of recent jobs, polling `GET /jobs` every 1.5s. There's no separate background script anymore — Manifest V3 doesn't fire `chrome.action.onClicked` when the action has a `default_popup`, so all the logic that used to live in `background.js` now lives in `popup.js`. Chrome-functional; the manifest loads in Firefox but the extension doesn't work there yet (Firefox's `chrome.*` isn't promise-based, `host_permissions` aren't auto-granted) — deliberately deferred. The extension itself has no OS-specific code (pure DOM scraping + `fetch`), so it works unpacked on macOS Chrome exactly as on Windows — only the backend's launch scripts differ per OS (see Commands).

**`.claude/skills/synthesize-recipes/SKILL.md`**: not code — plain-language instructions the acting model follows manually (`/synthesize-recipes` or asked to run it). Scans `pending/*.json`, cleans hashtags/filler/CTAs out of the description and transcript before synthesizing, writes an original (never verbatim) recipe to `<vault>/recipes/<slug>.md`, moves the job to `done/`. This is the actual "AI" step in the whole system — everything upstream is plain download/transcribe plumbing.

## Job Status & Concurrency

`backend/app/status.py` is a JSON-file-backed status registry (`backend/status/registry.json`, path configurable via `STATUS_DIR`), written atomically (temp file + rename) under a thread lock. `jobs.py` writes a status update at every pipeline stage (`queued` → `downloading` → `queued_for_transcription` → `transcribing` → `done`/`failed`), and every write regenerates a markdown table (`TikTok Recipe Log.md`) in the Obsidian vault — the permanent trace of every job, success or failure. `GET /jobs` serves the same registry to the extension popup. Table cells are escaped (`|` and embedded newlines) and link destinations get wrapped in `<...>` when they contain characters that would otherwise break `[text](dest)` syntax, since `creator`/`source_url` ultimately come from the extension's DOM scrape and aren't otherwise trusted.

`mark_synthesized` rejects a `recipe_path` that isn't a relative path resolving inside `<vault>/recipes/` — no absolute paths, no `..` escapes — since it's written to the vault log as a Markdown link and could otherwise point anywhere on disk.

**Transcription concurrency is hardcoded to 1** (`threading.Semaphore(1)` in `jobs.py`) — only one video transcribes at a time, though downloads still run unlimited in parallel. Queuing several videos in a burst is expected to show most of them sitting in `⏸️ Waiting to transcribe` — that's normal, not a hang.

The `synthesize-recipes` skill calls `python -m app.status mark_synthesized <video_id> <recipe_path>` (from `backend/`, inside its venv) after writing each recipe, so the vault table's Synthesized column links to it.

## Known operational requirements (found via live testing, not obvious from the code alone)

- **`yt-dlp` alone is blocked by TikTok's bot detection** on real videos ("Unexpected response from webpage request"). `requirements.in` pins `yt-dlp[curl-cffi]` for browser impersonation — this is required, not optional, confirmed against live TikTok.
- **`yt-dlp` needs periodic bumping.** It's in an arms race with TikTok; if downloads that used to work start failing with a bot-detection-shaped error, bump the pin in `requirements.in` and recompile (see Dependency management below) before assuming a code regression — don't `pip install -U yt-dlp` directly, or the fix won't outlive the next `pip install -r requirements.txt`.

## Dependency management

`backend/requirements.in` lists direct dependencies (source of truth, edit this). `backend/requirements.txt` is generated from it via `pip-compile --generate-hashes` — hash-locked and includes transitive dependencies, so `pip install -r requirements.txt` (unchanged) verifies every package it installs. Regenerate after editing `requirements.in`:

```bash
cd backend
pip install pip-tools
pip-compile --generate-hashes --output-file=requirements.txt requirements.in
```

`.github/workflows/ci.yml` runs `pytest`, a `pip-audit` vulnerability scan against the locked file, and the extension validation commands above on every push/PR. `.github/dependabot.yml` opens weekly update PRs for both the `backend` pip dependencies and the GitHub Actions themselves.

**Known deferred upgrade:** `pip-audit` currently flags CVEs in `starlette` (pulled in transitively by `fastapi`), fixed only by `starlette>=1.0.1` — which needs `fastapi` bumped from `0.115.0` to at least the `0.141.x` line (26 minor versions ahead as of 2026-09-08). That's real FastAPI/Starlette behavior-change surface our mocked unit tests won't fully cover, so it's deliberately not bundled into an unrelated fix — it needs its own upgrade-and-regression pass (full test suite plus a live-pipeline smoke test). Until then, the `dependency-audit` CI job runs `continue-on-error: true` so it reports without failing the build on this known, tracked issue.
- First transcription downloads the `small` Whisper model (~460MB) from Hugging Face with no progress output. Transcription itself shows no progress either — a `log_progress=True` kwarg was tried but isn't a real parameter on `faster-whisper` 1.0.3's `WhisperModel.transcribe()` (it crashed every real transcription until reverted; the fake test models accept `**kwargs` so this went undetected until live testing). Real progress would need iterating the `segments` generator incrementally instead of joining it in one line.
