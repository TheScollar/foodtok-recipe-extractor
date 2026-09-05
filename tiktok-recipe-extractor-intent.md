---
name: tiktok-recipe-extractor
description: TikTok recipe extraction tool — pulls recipes, transcribes videos, stores in Obsidian
---

## Intent

Extract recipes from TikTok food videos with minimal friction. User sees a recipe TikTok → hits browser extension button → structured recipe appears in Obsidian as markdown. No manual URL copying, no context switching.

## Core Flow

1. User is on TikTok watching a recipe video
2. User clicks browser extension button
3. Extension extracts video URL, description, creator info
4. Extension sends URL + metadata to local backend/processing service
5. Backend downloads complete video using yt-dlp
6. Backend extracts audio from video using ffmpeg
7. Backend transcribes audio using local Whisper
8. Backend synthesizes original recipe from description + transcript
9. Markdown file written directly to `/recipes/` folder in Obsidian Vault
10. Obsidian detects new file automatically
11. User sees structured recipe with attribution and source link

## Key Features

- Recipe extraction from TikTok description
- Video transcription (audio → text, local processing)
- Creator attribution and original video link
- Structured markdown output (Obsidian-ready)
- One-click browser extension trigger
- Output is transformed, original recipe (not TikTok reproduction)

## Output Format

Markdown file with:
- Recipe metadata (title, creator, link to original TikTok)
- Ingredients (synthesized from description + transcription)
- Steps (transformed into structured, original recipe format)
- Notes (derived from transcription, in own words)
- Attribution and source link

## Legal / Ethical

- Output is original, transformed recipe content (not reproduction of TikTok video/description)
- Always credit and link to original TikTok creator
- Intent to publish recipes publicly (fair use via transformation)
- Browser extension scrapes public data (no API credentials needed)
- Recipes themselves are not copyrightable; transformation plus attribution provides legal ground

## Architecture & Decisions

- Short term: Browser Extension (Chrome/Firefox) + local backend
- Long term: iOS App
- Backend: Python + FastAPI (local server, localhost:5000)
- Video download: yt-dlp (handles TikTok URLs)
- Audio extraction: ffmpeg
- Transcription: Whisper (local)
- Browser Extension: Vanilla JavaScript (sends URL + metadata to backend)
- Communication: HTTP POST from extension to backend
- TikTok access: Extension scrapes public metadata (URL, description, creator info)
- Backend downloads video, not extension (cleaner, no browser constraints)
- Obsidian integration: Backend writes directly to local Vault `/recipes/` folder
- Obsidian auto-detects new recipe files

## Implementation Best Practices

Adopted from reviewing [pick-a-recipe](https://github.com/pickeld/pick-a-recipe) (similar open-source tool, TikTok/YouTube/Instagram → recipe manager). Scoped down to what applies to a TikTok-only, single-user desktop backend.

**Video download (yt-dlp)**
- Base opts: `quiet: True`, `no_warnings: True`
- Format selector: `"best[ext=mp4]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best"` with `merge_output_format: "mp4"` — guarantees a single merged mp4 even when TikTok serves separate video/audio streams
- Two-phase fetch: call with `skip_download: True` first to pull metadata (description, creator, etc.), fail fast before downloading the full video
- **TikTok-specific retry logic**: TikTok intermittently fails with bot-detection-flavored errors (error text containing `"universal data for rehydration"` or `"unexpected response from webpage"`). Retry these up to 3× with 2s delays — don't treat them as permanent failures
- Cache by video ID: download to `<tmp>/<video_id>/<video_id>.mp4`, skip re-download if the file already exists (cheap idempotency for retries/dev iteration)

**Transcription**
- Use `faster-whisper` (not vanilla `openai-whisper`) — same model weights, notably faster on CPU
- Extract audio to mono WAV @ 16kHz via ffmpeg (Whisper's native input format) and cache the extracted audio file so retries skip re-extraction
- Expose model size (`tiny`→`large`) and device/compute-type (`cpu`/`cuda`, `float16`/`int8`/`auto`) as config, even though desktop-only

**Recipe synthesis**
- Send transcript + TikTok description together in one LLM prompt so it cross-references audio against on-screen/caption text, rather than treating them as independent sources
- Target **Schema.org Recipe** JSON as the intermediate structure (`recipeIngredient`, `recipeInstructions`, `recipeYield`, `prepTime`/`cookTime`/`totalTime`, `nutrition`) before rendering to markdown — stable format, free interop if exporting elsewhere later
- Parse LLM output defensively: strip markdown code-fences before `json.loads`, retry up to 3× on `JSONDecodeError`
- Post-process ingredients: case-insensitive dedup, merge quantities when units match

## Nice-to-Haves (Future)

- Web or mobile interface for browsing/searching recipes
- Recipe filtering/tagging
- Nutrition data enrichment
- iOS App version

## Timeline

TBD
