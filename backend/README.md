# TikTok Recipe Extractor — Backend

Local FastAPI service that downloads a TikTok video, transcribes it, and
queues it for recipe synthesis (done separately by the `synthesize-recipes`
Claude Code skill).

## Setup

1. Install [ffmpeg](https://ffmpeg.org/download.html) and make sure it's on your PATH.
   **If you just installed it, open a fresh terminal before continuing** —
   an already-open shell (and anything launched from it) won't see the
   updated PATH until it's restarted, even though the install itself
   succeeded. This bit us during initial testing: `uvicorn` kept saying it
   couldn't find `ffmpeg` from a terminal that predated the install.
2. Create a virtual environment and install dependencies:

   ```bash
   cd backend
   python -m venv .venv
   source .venv/Scripts/activate   # Windows Git Bash
   pip install -r requirements.txt
   ```

   `requirements.txt` pins `yt-dlp[curl-cffi]` — the `curl-cffi` extra
   provides browser impersonation, which is **required**, not optional:
   plain `yt-dlp` gets blocked by TikTok's bot detection ("Unexpected
   response from webpage request") on essentially every real video. This
   was confirmed against live TikTok during testing, not a theoretical
   concern.
3. Copy `.env.example` to `.env` and set `OBSIDIAN_VAULT_PATH` to your vault's
   path. `PENDING_DIR`/`DONE_DIR`/`TMP_DIR` default to folders relative to
   wherever you run the server from. `.env` is loaded automatically
   (via `python-dotenv`) — no extra flag needed. `STATUS_DIR` (default
   `./status`) holds the job status registry the extension popup and vault
   log table both read from.

## Run

On Windows, double-click `start-server.bat` (or run it from a terminal) to
activate the venv and start the server in one step; `stop-server.bat` stops
whatever is listening on port 5000, even if you've lost track of which
window it's running in.

Manually:
```bash
uvicorn app.main:app --host 127.0.0.1 --port 5000
```

Always bind `127.0.0.1`, not `0.0.0.0` — there's no authentication, by
design, on the assumption that only this machine can reach it.

The server is not a persistent service — it only runs as long as the
terminal/window is open. Closing it (or Ctrl+C) stops it; the extension
will show "Failed to queue" until it's started again.

**First transcription will be slow**: `faster-whisper` downloads the
`small` model (~460MB) from Hugging Face the first time it runs, with no
progress shown for that part. After that, transcription itself shows
live percentage progress in this terminal.

**yt-dlp needs periodic updates.** It's in a permanent arms race with
TikTok's anti-bot measures; if downloads that used to work suddenly start
failing with a webpage/bot-detection error, run
`pip install -U yt-dlp` in the venv before assuming something else broke.

## Test

```bash
pytest
```

Tests never touch real TikTok or the network — they mock `yt-dlp`,
`ffmpeg`, and `faster-whisper` throughout. Live pipeline verification
(real download → transcribe → job file) has to be done by hand, e.g. via
`curl -X POST http://127.0.0.1:5000/jobs -H "Content-Type: application/json" -d '{"url": "...", "description": "...", "creator": "..."}'`
or by actually clicking the browser extension on a real video.
