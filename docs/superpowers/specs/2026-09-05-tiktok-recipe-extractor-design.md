---
title: TikTok Recipe Extractor — Design
date: 2026-09-05
status: approved
---

## Overview

A low-friction pipeline for turning a TikTok recipe video into a structured, original recipe stored as markdown in an Obsidian vault. A browser extension captures the video when the user is watching it; a local backend downloads and transcribes it; a manually-run Claude Code skill synthesizes the final recipe. No cloud LLM API and no persistent database — the system stays entirely local except for the video download itself, and recipe synthesis rides on the user's existing Claude subscription instead of a metered API.

## Goals

- One click on a TikTok video (via browser extension) queues it for processing with no further manual data entry
- Fully local video download, audio extraction, and transcription
- Recipe synthesis produces an original, transformed recipe (not a reproduction of the TikTok description/transcript), with attribution and a source link
- Output lands directly in the Obsidian vault as markdown, auto-detected by Obsidian
- Batchable: process several queued videos in one skill run rather than requiring one interaction per video

## Non-Goals (v1)

- No on-screen text/frame extraction (OCR or vision-model analysis of video frames) — only spoken transcript + written description are used
- No cloud LLM API integration (OpenAI/Gemini) for synthesis — synthesis runs as a manually-invoked Claude Code skill
- No support for platforms other than TikTok
- No job queue, worker pool, or database — single-user, filesystem-based state (`pending/` / `done/` folders) is sufficient
- No extension-side status list/history UI — a toast confirmation is enough
- No iOS app (long-term idea, tracked separately, not part of this design)

## Architecture & Data Flow

```
TikTok video page
      │ (click extension button)
      ▼
Browser Extension (Chrome/Firefox, Manifest V3, vanilla JS)
  - Scrapes: video URL, full description text, creator handle
  - POST → local backend
      │
      ▼
Backend (Python + FastAPI, localhost:5000)
  1. Receive URL + description + creator → validate, derive video_id
  2. Download video via yt-dlp (TikTok bot-detection retry logic)
  3. Extract audio via ffmpeg → mono WAV @ 16kHz
  4. Transcribe via faster-whisper
  5. Delete video + audio files (no longer needed after successful transcription)
  6. Write job payload to pending/<video_id>.json
  7. Return 202 "queued" ack to extension (fire-and-forget)
      │
      ▼ (whenever the user chooses — batched)
Claude Code Skill (invoked manually, no arguments)
  - Scans pending/*.json
  - For each job: cleans noisy inputs, synthesizes a structured recipe,
    renders markdown, writes to Obsidian vault, moves job to done/
      │
      ▼
Obsidian auto-detects new recipe file in /recipes/
```

## Components

### Browser Extension

- Manifest V3, vanilla JavaScript, targets Chrome and Firefox
- Content script active on `tiktok.com` video pages
- On click of the extension's action button:
  - Reads the video URL from the current page
  - Scrapes the description/caption text and creator handle from the DOM (TikTok exposes no usable public API for this without authentication)
  - `POST http://localhost:5000/jobs` with `{ url, description, creator }`
- Feedback: a toast/badge showing "Queued for processing" on success, or an error toast (e.g. "Backend not running") on failure. No retry logic in the extension, no persistent history — the backend's `pending/`/`done/` folders are the source of truth for what's been processed.

### Backend (FastAPI)

- Single endpoint: `POST /jobs`
  - Validates the payload (valid TikTok URL, non-empty fields)
  - Derives `video_id` from the URL (TikTok's own numeric video ID)
  - If `pending/<video_id>.json` or `done/<video_id>.json` already exists, short-circuits and returns "already processed/queued" instead of re-downloading
  - Otherwise kicks off processing as a background task and immediately returns `202 Accepted` with `{ video_id }`
- Processing pipeline, adapted from best practices observed in [pick-a-recipe](https://github.com/pickeld/pick-a-recipe):
  - **Download (yt-dlp):** two-phase fetch — `skip_download: True` first to pull metadata and fail fast, then the real download with format selector `"best[ext=mp4]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best"` and `merge_output_format: "mp4"`. TikTok-specific retry: up to 3 attempts with 2s delay when the error text matches known transient bot-detection failures (e.g. "universal data for rehydration", "unexpected response from webpage"). Downloads cached at `<tmp>/<video_id>/<video_id>.mp4`; an existing file is reused rather than re-downloaded.
  - **Audio extraction (ffmpeg):** convert to mono WAV @ 16kHz (Whisper's native input format); cached similarly to avoid redundant extraction on retry.
  - **Transcription (faster-whisper):** configurable model size (default `small`) and device/compute type (default `cpu`/`int8`); language auto-detected unless configured.
  - **Cleanup:** on success, delete the downloaded video and extracted audio (no longer needed — v1 does no frame/OCR analysis). On failure at any pipeline stage, leave video/audio on disk for inspection and do **not** write a `pending/` job file, so nothing gets synthesized from incomplete data.
- Configuration (`.env` / `config.py`): `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `PENDING_DIR`, `DONE_DIR`, `OBSIDIAN_VAULT_PATH`.
- No database. Job state lives entirely as files in `pending/` and `done/`. No job queue or worker pool — single-user, low-volume usage doesn't need concurrency control beyond what the OS gives a background task.

### Job File Format — `pending/<video_id>.json`

```json
{
  "video_id": "7123456789",
  "source_url": "https://www.tiktok.com/@creator/video/7123456789",
  "creator": "@creator",
  "description": "raw scraped caption text, hashtags included",
  "transcript": "raw whisper transcript text",
  "created_at": "2026-09-05T14:00:00Z"
}
```

The backend does **no** pre-parsing of `description` or `transcript` beyond capturing the raw text — all interpretation happens in one place, the synthesis skill, so there's exactly one component responsible for "what counts as recipe content."

### Synthesis Skill

Invoked manually in Claude Code with no arguments.

1. Scans `pending/*.json` for unprocessed jobs.
2. For each job, **cleans the noisy inputs before structuring**:
   - `description` typically mixes real recipe content with hashtags, emojis, calls-to-action ("follow for more", "link in bio"), and unrelated commentary — only text describing ingredients/quantities/steps/tips is kept.
   - `transcript` typically mixes recipe narration with filler speech, tangents, and sponsor mentions — same filtering applies.
   - This cleaning is not a separate pass; it's an explicit instruction baked into the synthesis prompt itself, so the model both filters and structures in one step.
3. Synthesizes a structured recipe (Schema.org Recipe shape: `name`, `description`, `recipeIngredient`, `recipeInstructions`, `recipeYield`, `prepTime`/`cookTime`/`totalTime`) from the cleaned content — an original, transformed recipe, not a reproduction of the source text.
4. Renders the structure to markdown per the intent doc's output format: metadata (title, creator, source link), ingredients, steps, notes (in the skill's own words), attribution.
5. Writes the file to `<OBSIDIAN_VAULT_PATH>/recipes/<slug>.md`.
6. Moves the job file from `pending/` to `done/`.

Idempotent: files already in `done/` are never reprocessed. If the skill is interrupted mid-run, unprocessed files simply remain in `pending/` for the next run.

## Error Handling

| Failure | Behavior |
|---|---|
| Extension can't reach backend | Toast: "Backend not running". No retry from the extension. |
| yt-dlp: TikTok transient bot-detection error | Retry up to 3× with 2s delay. |
| yt-dlp: other failure (private/deleted/geo-blocked video) | Fail the job immediately, log a translated error message server-side. No `pending/` file written. |
| Transcription failure | Log the error; video/audio left on disk for inspection instead of being deleted. No `pending/` file written. |
| Duplicate submission (job already `pending/` or `done/`) | Backend short-circuits, returns "already processed/queued", no re-download. |
| Synthesis skill hits a bad job (malformed/empty content) | Skip that job, leave it in `pending/`, print a warning, continue with the rest of the batch rather than aborting. |

## Testing Strategy

- **Backend:** unit tests for the yt-dlp wrapper (retry logic, video_id parsing) and the ffmpeg/whisper pipeline, using small fixture videos or mocked subprocess calls — avoid hitting real TikTok in CI.
- **Extension:** manual testing only for v1; the surface (one button, one POST) is small enough that automated browser-extension testing isn't worth the setup cost yet.
- **Synthesis skill:** not unit-testable in the traditional sense (prompt-driven). Validated by running it against a handful of real `pending/` fixtures and reviewing the resulting markdown by hand.

## Open Items / Future Work

- On-screen text/frame extraction (deferred; add if transcript + description prove insufficient for videos that show ingredients as text overlays only)
- Extension status/history UI (deferred; filesystem folders are the source of truth for v1)
- iOS app (long-term, separate design)
- Web/mobile interface for browsing and searching recipes, tagging, nutrition enrichment (from the original intent doc's nice-to-haves; unchanged, still future)
