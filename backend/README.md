# TikTok Recipe Extractor — Backend

Local FastAPI service that downloads a TikTok video, transcribes it, and
queues it for recipe synthesis (done separately by the `synthesize-recipes`
Claude Code skill).

## Setup

1. Install [ffmpeg](https://ffmpeg.org/download.html) and make sure it's on your PATH.
2. Create a virtual environment and install dependencies:

   ```bash
   cd backend
   python -m venv .venv
   source .venv/Scripts/activate   # Windows Git Bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and set `OBSIDIAN_VAULT_PATH` to your vault's
   path. `PENDING_DIR`/`DONE_DIR`/`TMP_DIR` default to folders relative to
   wherever you run the server from.

## Run

```bash
uvicorn app.main:app --host 127.0.0.1 --port 5000
```

## Test

```bash
pytest
```
