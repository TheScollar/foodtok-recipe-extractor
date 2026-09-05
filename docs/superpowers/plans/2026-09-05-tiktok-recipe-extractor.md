# TikTok Recipe Extractor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a browser extension + local FastAPI backend that downloads a TikTok recipe video, transcribes it, and queues it for a manually-run Claude Code skill that synthesizes an original recipe into the user's Obsidian vault.

**Architecture:** Extension scrapes the TikTok page and POSTs to a local FastAPI backend, which downloads (yt-dlp), extracts audio (ffmpeg), transcribes (faster-whisper), and writes a job JSON file to `pending/`. A separately-invoked Claude Code skill scans `pending/`, synthesizes and writes recipe markdown into the Obsidian vault, and moves each job to `done/`. No database, no job queue, no cloud LLM API.

**Tech Stack:** Python 3.11+, FastAPI, yt-dlp, ffmpeg (system binary), faster-whisper, pytest; vanilla JS browser extension (Manifest V3); a Claude Code project skill (Markdown).

**Spec:** `docs/superpowers/specs/2026-09-05-tiktok-recipe-extractor-design.md`

## Global Constraints

- Python 3.11+ for the backend.
- No cloud LLM API calls anywhere in the backend or extension — recipe synthesis happens only in the manually-invoked Claude Code skill (Task 7).
- No database and no job queue/worker pool — job state is files in `pending/` and `done/` only.
- Backend is a single endpoint (`POST /jobs`); no other HTTP surface for v1.
- Extension is Manifest V3, vanilla JavaScript, no build step or bundler.
- TikTok-only: no other video platform support.
- Video/audio files are deleted after a successful pipeline run; kept on disk (not cleaned up) after a failed run, for inspection.

---

## File Structure

```
backend/
  requirements.txt        # pinned dependencies
  pytest.ini               # pythonpath=. so `import app...` works from backend/
  .env.example             # documents all config env vars with defaults
  README.md                # setup + run + test instructions
  app/
    __init__.py
    config.py               # Settings dataclass + load_settings()
    downloader.py           # yt-dlp wrapper: fetch_video_id, download_video
    transcriber.py          # ffmpeg audio extraction + faster-whisper transcription
    jobs.py                 # JobRequest, pending/done file I/O, pipeline orchestration
    main.py                 # FastAPI app, POST /jobs
  tests/
    test_config.py
    test_downloader.py
    test_transcriber.py
    test_jobs.py
    test_main.py

extension/
  manifest.json             # MV3 manifest, activeTab + scripting permissions
  background.js             # scrape-on-click, POST to backend, badge feedback

.claude/
  skills/
    synthesize-recipes/
      SKILL.md              # manual recipe-synthesis skill
```

Each backend module has one responsibility: `config` (settings only), `downloader` (get a video onto disk), `transcriber` (get text from that video), `jobs` (tie those two together and manage file-based job state), `main` (HTTP surface, thin — delegates everything to `jobs`). This keeps each file small enough to hold in context and lets `jobs.py`'s tests mock `downloader`/`transcriber` as black boxes rather than re-testing their internals.

---

### Task 1: Backend scaffolding & config

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/pytest.ini`
- Create: `backend/.env.example`
- Create: `backend/README.md`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Produces: `Settings` (frozen dataclass: `whisper_model: str`, `whisper_device: str`, `whisper_compute_type: str`, `pending_dir: Path`, `done_dir: Path`, `obsidian_vault_path: Path`, `tmp_dir: Path`), `load_settings() -> Settings`.

- [ ] **Step 1: Create the backend directory and an empty package**

```bash
mkdir -p "backend/app" "backend/tests"
touch "backend/app/__init__.py"
```

- [ ] **Step 2: Write the failing test**

Create `backend/tests/test_config.py`:

```python
from pathlib import Path

from app.config import load_settings


def test_defaults(monkeypatch):
    for var in [
        "WHISPER_MODEL", "WHISPER_DEVICE", "WHISPER_COMPUTE_TYPE",
        "PENDING_DIR", "DONE_DIR", "OBSIDIAN_VAULT_PATH", "TMP_DIR",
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


def test_env_override(monkeypatch):
    monkeypatch.setenv("WHISPER_MODEL", "large-v3")
    monkeypatch.setenv("OBSIDIAN_VAULT_PATH", "/vault/recipes-vault")

    settings = load_settings()

    assert settings.whisper_model == "large-v3"
    assert settings.obsidian_vault_path == Path("/vault/recipes-vault")
```

- [ ] **Step 3: Create `backend/pytest.ini` so tests can `import app`**

```ini
[pytest]
pythonpath = .
```

- [ ] **Step 4: Set up the virtual environment and pytest, then run the test to see it fail**

```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate
pip install pytest
pytest tests/test_config.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.config'` (or `'app'`).

- [ ] **Step 5: Implement `backend/app/config.py`**

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    whisper_model: str
    whisper_device: str
    whisper_compute_type: str
    pending_dir: Path
    done_dir: Path
    obsidian_vault_path: Path
    tmp_dir: Path


def load_settings() -> Settings:
    return Settings(
        whisper_model=os.getenv("WHISPER_MODEL", "small"),
        whisper_device=os.getenv("WHISPER_DEVICE", "cpu"),
        whisper_compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"),
        pending_dir=Path(os.getenv("PENDING_DIR", "./pending")),
        done_dir=Path(os.getenv("DONE_DIR", "./done")),
        obsidian_vault_path=Path(os.getenv("OBSIDIAN_VAULT_PATH", "./vault")),
        tmp_dir=Path(os.getenv("TMP_DIR", "./tmp")),
    )
```

- [ ] **Step 6: Run the test to verify it passes**

```bash
pytest tests/test_config.py -v
```

Expected: `2 passed`.

- [ ] **Step 7: Create the remaining scaffolding files**

`backend/requirements.txt`:

```
fastapi==0.115.0
uvicorn[standard]==0.30.6
httpx==0.27.2
pydantic==2.9.2
yt-dlp==2024.8.6
faster-whisper==1.0.3
pytest==8.3.3
```

`backend/.env.example`:

```
WHISPER_MODEL=small
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
PENDING_DIR=./pending
DONE_DIR=./done
OBSIDIAN_VAULT_PATH=/path/to/your/Obsidian/Vault
TMP_DIR=./tmp
```

`backend/README.md`:

```markdown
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
uvicorn app.main:app --host 0.0.0.0 --port 5000
```

## Test

```bash
pytest
```
```

- [ ] **Step 8: Install full dependencies (needed by later tasks) and commit**

```bash
pip install -r requirements.txt
git add backend/
git commit -m "Add backend scaffolding and config loader

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 2: Video downloader (yt-dlp)

**Files:**
- Create: `backend/app/downloader.py`
- Test: `backend/tests/test_downloader.py`

**Interfaces:**
- Consumes: none (stdlib + `yt_dlp` package installed in Task 1).
- Produces: `DownloadError(Exception)`, `fetch_video_id(url: str) -> str`, `download_video(url: str, video_id: str, tmp_dir: Path) -> Path`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_downloader.py`:

```python
from pathlib import Path

import pytest

from app import downloader
from app.downloader import DownloadError, download_video, fetch_video_id


class _FakeYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        return {"id": "12345"}

    def download(self, urls):
        return None


def test_fetch_video_id_returns_id(monkeypatch):
    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FakeYDL)
    assert fetch_video_id("https://www.tiktok.com/@chef/video/12345") == "12345"


def test_fetch_video_id_raises_on_extract_failure(monkeypatch):
    class _FailingYDL(_FakeYDL):
        def extract_info(self, url, download=False):
            raise RuntimeError("network error")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FailingYDL)
    with pytest.raises(DownloadError):
        fetch_video_id("https://www.tiktok.com/@chef/video/12345")


def test_download_video_writes_file(monkeypatch, tmp_path):
    def _fake_download(self, urls):
        Path(self.opts["outtmpl"]).write_bytes(b"fake video bytes")

    monkeypatch.setattr(_FakeYDL, "download", _fake_download)
    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FakeYDL)

    result = download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert result == tmp_path / "12345" / "12345.mp4"
    assert result.read_bytes() == b"fake video bytes"


def test_download_video_reuses_existing_file(monkeypatch, tmp_path):
    dest_dir = tmp_path / "12345"
    dest_dir.mkdir()
    dest_path = dest_dir / "12345.mp4"
    dest_path.write_bytes(b"already downloaded")

    def _fail_if_called(opts):
        raise AssertionError("YoutubeDL should not be constructed when file already exists")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _fail_if_called)

    result = download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert result == dest_path
    assert result.read_bytes() == b"already downloaded"


def test_download_video_retries_tiktok_then_succeeds(monkeypatch, tmp_path):
    attempts = []

    class _FlakyYDL(_FakeYDL):
        def download(self, urls):
            attempts.append(1)
            if len(attempts) < 2:
                raise RuntimeError("unexpected response from webpage")
            Path(self.opts["outtmpl"]).write_bytes(b"video after retry")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FlakyYDL)
    monkeypatch.setattr(downloader.time, "sleep", lambda seconds: None)

    result = download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert len(attempts) == 2
    assert result.read_bytes() == b"video after retry"


def test_download_video_gives_up_on_non_retryable_error(monkeypatch, tmp_path):
    class _BrokenYDL(_FakeYDL):
        def download(self, urls):
            raise RuntimeError("video unavailable")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _BrokenYDL)

    with pytest.raises(DownloadError):
        download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
pytest tests/test_downloader.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.downloader'`.

- [ ] **Step 3: Implement `backend/app/downloader.py`**

```python
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp


class DownloadError(Exception):
    """Raised when a video's metadata or content cannot be downloaded."""


_RETRYABLE_ERROR_SNIPPETS = (
    "universal data for rehydration",
    "unexpected response from webpage",
)
_TIKTOK_HOSTS = ("tiktok.com", "www.tiktok.com")


def _is_tiktok(url: str) -> bool:
    return urlparse(url).netloc in _TIKTOK_HOSTS


def _is_retryable(error: Exception) -> bool:
    message = str(error).lower()
    return any(snippet in message for snippet in _RETRYABLE_ERROR_SNIPPETS)


def fetch_video_id(url: str) -> str:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise DownloadError(f"could not fetch metadata for {url}: {exc}") from exc
    video_id = info.get("id") if info else None
    if not video_id:
        raise DownloadError(f"no video id found for {url}")
    return video_id


def download_video(url: str, video_id: str, tmp_dir: Path) -> Path:
    dest_dir = tmp_dir / video_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{video_id}.mp4"
    if dest_path.exists():
        return dest_path

    opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "best[ext=mp4]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best",
        "merge_output_format": "mp4",
        "outtmpl": str(dest_path),
    }
    attempts = 3 if _is_tiktok(url) else 1
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            if not dest_path.exists():
                raise DownloadError(f"yt-dlp reported success but {dest_path} is missing")
            return dest_path
        except DownloadError:
            raise
        except Exception as exc:
            last_error = exc
            if attempt < attempts and _is_retryable(exc):
                time.sleep(2)
                continue
            break
    raise DownloadError(f"failed to download {url}: {last_error}") from last_error
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
pytest tests/test_downloader.py -v
```

Expected: `6 passed`.

- [ ] **Step 5: Commit**

```bash
git add backend/app/downloader.py backend/tests/test_downloader.py
git commit -m "Add yt-dlp downloader with TikTok retry logic

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 3: Audio extraction & transcription

**Files:**
- Create: `backend/app/transcriber.py`
- Test: `backend/tests/test_transcriber.py`

**Interfaces:**
- Consumes: none (stdlib `subprocess` + `faster_whisper` package installed in Task 1).
- Produces: `TranscriptionError(Exception)`, `extract_audio(video_path: Path) -> Path`, `transcribe(audio_path: Path, model_size: str, device: str, compute_type: str) -> str`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_transcriber.py`:

```python
from pathlib import Path

import pytest

from app import transcriber
from app.transcriber import TranscriptionError, extract_audio, transcribe


class _FakeCompletedProcess:
    def __init__(self, returncode, stderr=""):
        self.returncode = returncode
        self.stderr = stderr


def test_extract_audio_runs_ffmpeg_and_returns_wav_path(monkeypatch, tmp_path):
    video_path = tmp_path / "12345.mp4"
    video_path.write_bytes(b"fake video")
    captured = {}

    def _fake_run(cmd, capture_output, text):
        captured["cmd"] = cmd
        Path(cmd[-1]).write_bytes(b"fake wav")
        return _FakeCompletedProcess(returncode=0)

    monkeypatch.setattr(transcriber.subprocess, "run", _fake_run)

    result = extract_audio(video_path)

    assert result == video_path.with_suffix(".wav")
    assert result.read_bytes() == b"fake wav"
    assert captured["cmd"][0] == "ffmpeg"
    assert "-ar" in captured["cmd"] and "16000" in captured["cmd"]
    assert "-ac" in captured["cmd"] and "1" in captured["cmd"]


def test_extract_audio_reuses_existing_wav(monkeypatch, tmp_path):
    video_path = tmp_path / "12345.mp4"
    video_path.write_bytes(b"fake video")
    audio_path = video_path.with_suffix(".wav")
    audio_path.write_bytes(b"already extracted")

    def _fail_if_called(*args, **kwargs):
        raise AssertionError("ffmpeg should not run when the wav already exists")

    monkeypatch.setattr(transcriber.subprocess, "run", _fail_if_called)

    result = extract_audio(video_path)

    assert result == audio_path
    assert result.read_bytes() == b"already extracted"


def test_extract_audio_raises_on_ffmpeg_failure(monkeypatch, tmp_path):
    video_path = tmp_path / "12345.mp4"
    video_path.write_bytes(b"fake video")

    def _fake_run(cmd, capture_output, text):
        return _FakeCompletedProcess(returncode=1, stderr="ffmpeg exploded")

    monkeypatch.setattr(transcriber.subprocess, "run", _fake_run)

    with pytest.raises(TranscriptionError):
        extract_audio(video_path)


class _FakeSegment:
    def __init__(self, text):
        self.text = text


class _FakeWhisperModel:
    def __init__(self, model_size, device, compute_type):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type

    def transcribe(self, audio_path):
        segments = [_FakeSegment(" Preheat the oven. "), _FakeSegment(" Mix the batter. ")]
        return segments, {"language": "en"}


def test_transcribe_joins_segment_text(monkeypatch, tmp_path):
    transcriber._model_cache.clear()
    audio_path = tmp_path / "12345.wav"
    audio_path.write_bytes(b"fake wav")
    monkeypatch.setattr(transcriber, "WhisperModel", _FakeWhisperModel)

    result = transcribe(audio_path, "small", "cpu", "int8")

    assert result == "Preheat the oven. Mix the batter."


def test_transcribe_reuses_cached_model(monkeypatch, tmp_path):
    transcriber._model_cache.clear()
    audio_path = tmp_path / "12345.wav"
    audio_path.write_bytes(b"fake wav")
    instances = []

    class _CountingModel(_FakeWhisperModel):
        def __init__(self, model_size, device, compute_type):
            super().__init__(model_size, device, compute_type)
            instances.append(self)

    monkeypatch.setattr(transcriber, "WhisperModel", _CountingModel)

    transcribe(audio_path, "small", "cpu", "int8")
    transcribe(audio_path, "small", "cpu", "int8")

    assert len(instances) == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
pytest tests/test_transcriber.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.transcriber'`.

- [ ] **Step 3: Implement `backend/app/transcriber.py`**

```python
from __future__ import annotations

import subprocess
from pathlib import Path

from faster_whisper import WhisperModel


class TranscriptionError(Exception):
    """Raised when audio extraction or transcription fails."""


_model_cache: dict[tuple[str, str, str], WhisperModel] = {}


def extract_audio(video_path: Path) -> Path:
    audio_path = video_path.with_suffix(".wav")
    if audio_path.exists():
        return audio_path

    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-ac", "1", "-ar", "16000", "-vn", str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise TranscriptionError(f"ffmpeg failed for {video_path}: {result.stderr}")
    return audio_path


def _get_model(model_size: str, device: str, compute_type: str) -> WhisperModel:
    key = (model_size, device, compute_type)
    if key not in _model_cache:
        _model_cache[key] = WhisperModel(model_size, device=device, compute_type=compute_type)
    return _model_cache[key]


def transcribe(audio_path: Path, model_size: str, device: str, compute_type: str) -> str:
    model = _get_model(model_size, device, compute_type)
    segments, _info = model.transcribe(str(audio_path))
    return " ".join(segment.text.strip() for segment in segments).strip()
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
pytest tests/test_transcriber.py -v
```

Expected: `5 passed`.

- [ ] **Step 5: Commit**

```bash
git add backend/app/transcriber.py backend/tests/test_transcriber.py
git commit -m "Add ffmpeg audio extraction and faster-whisper transcription

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 4: Job orchestration & pending/done file state

**Files:**
- Create: `backend/app/jobs.py`
- Test: `backend/tests/test_jobs.py`

**Interfaces:**
- Consumes: `Settings` (Task 1, `app.config`); `DownloadError`, `fetch_video_id`, `download_video` (Task 2, `app.downloader`); `TranscriptionError`, `extract_audio`, `transcribe` (Task 3, `app.transcriber`).
- Produces: `JobRequest` (frozen dataclass: `url: str`, `description: str`, `creator: str`), `JobAlreadyExists(Exception)` (has `.video_id`), `job_exists(video_id: str, settings: Settings) -> bool`, `write_pending_job(video_id: str, request: JobRequest, transcript: str, settings: Settings) -> Path`, `check_new_job(url: str, settings: Settings) -> str`, `process_job(video_id: str, request: JobRequest, settings: Settings) -> Path`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_jobs.py`:

```python
import json
from pathlib import Path

import pytest

from app import jobs as jobs_module
from app.config import Settings
from app.downloader import DownloadError
from app.jobs import JobAlreadyExists, JobRequest, check_new_job, job_exists, process_job, write_pending_job


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        whisper_model="small",
        whisper_device="cpu",
        whisper_compute_type="int8",
        pending_dir=tmp_path / "pending",
        done_dir=tmp_path / "done",
        obsidian_vault_path=tmp_path / "vault",
        tmp_dir=tmp_path / "tmp",
    )


def test_job_exists_false_when_no_files(tmp_path):
    assert job_exists("12345", _settings(tmp_path)) is False


def test_job_exists_true_for_pending(tmp_path):
    settings = _settings(tmp_path)
    settings.pending_dir.mkdir(parents=True)
    (settings.pending_dir / "12345.json").write_text("{}")
    assert job_exists("12345", settings) is True


def test_job_exists_true_for_done(tmp_path):
    settings = _settings(tmp_path)
    settings.done_dir.mkdir(parents=True)
    (settings.done_dir / "12345.json").write_text("{}")
    assert job_exists("12345", settings) is True


def test_write_pending_job_creates_expected_payload(tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(
        url="https://www.tiktok.com/@chef/video/12345",
        description="raw caption #food",
        creator="@chef",
    )

    path = write_pending_job("12345", request, "transcribed text", settings)

    assert path == settings.pending_dir / "12345.json"
    payload = json.loads(path.read_text())
    assert payload["video_id"] == "12345"
    assert payload["source_url"] == request.url
    assert payload["creator"] == "@chef"
    assert payload["description"] == "raw caption #food"
    assert payload["transcript"] == "transcribed text"
    assert "created_at" in payload


def test_check_new_job_returns_video_id(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")

    assert check_new_job("https://www.tiktok.com/@chef/video/12345", settings) == "12345"


def test_check_new_job_raises_when_already_queued(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    settings.pending_dir.mkdir(parents=True)
    (settings.pending_dir / "12345.json").write_text("{}")
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")

    with pytest.raises(JobAlreadyExists):
        check_new_job("https://www.tiktok.com/@chef/video/12345", settings)


def test_process_job_downloads_transcribes_writes_and_cleans_up(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(
        url="https://www.tiktok.com/@chef/video/12345",
        description="raw caption",
        creator="@chef",
    )

    video_path = settings.tmp_dir / "12345" / "12345.mp4"
    video_path.parent.mkdir(parents=True)
    video_path.write_bytes(b"video")
    audio_path = video_path.with_suffix(".wav")
    audio_path.write_bytes(b"audio")

    monkeypatch.setattr(jobs_module, "download_video", lambda url, video_id, tmp_dir: video_path)
    monkeypatch.setattr(jobs_module, "extract_audio", lambda path: audio_path)
    monkeypatch.setattr(jobs_module, "transcribe", lambda path, model, device, compute: "the transcript")

    result_path = process_job("12345", request, settings)

    payload = json.loads(result_path.read_text())
    assert payload["transcript"] == "the transcript"
    assert not video_path.exists()
    assert not audio_path.exists()


def test_process_job_propagates_download_error(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")

    def _raise(url, video_id, tmp_dir):
        raise DownloadError("boom")

    monkeypatch.setattr(jobs_module, "download_video", _raise)

    with pytest.raises(DownloadError):
        process_job("12345", request, settings)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
pytest tests/test_jobs.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.jobs'`.

- [ ] **Step 3: Implement `backend/app/jobs.py`**

```python
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .downloader import download_video, fetch_video_id
from .transcriber import extract_audio, transcribe


class JobAlreadyExists(Exception):
    def __init__(self, video_id: str):
        super().__init__(f"video {video_id} already queued or processed")
        self.video_id = video_id


@dataclass(frozen=True)
class JobRequest:
    url: str
    description: str
    creator: str


def job_exists(video_id: str, settings: Settings) -> bool:
    return (settings.pending_dir / f"{video_id}.json").exists() or (
        settings.done_dir / f"{video_id}.json"
    ).exists()


def write_pending_job(video_id: str, request: JobRequest, transcript: str, settings: Settings) -> Path:
    settings.pending_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "video_id": video_id,
        "source_url": request.url,
        "creator": request.creator,
        "description": request.description,
        "transcript": transcript,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    path = settings.pending_dir / f"{video_id}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def check_new_job(url: str, settings: Settings) -> str:
    video_id = fetch_video_id(url)
    if job_exists(video_id, settings):
        raise JobAlreadyExists(video_id)
    return video_id


def process_job(video_id: str, request: JobRequest, settings: Settings) -> Path:
    video_path = download_video(request.url, video_id, settings.tmp_dir)
    audio_path = extract_audio(video_path)
    transcript = transcribe(
        audio_path, settings.whisper_model, settings.whisper_device, settings.whisper_compute_type
    )
    job_path = write_pending_job(video_id, request, transcript, settings)
    video_path.unlink(missing_ok=True)
    audio_path.unlink(missing_ok=True)
    return job_path
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
pytest tests/test_jobs.py -v
```

Expected: `8 passed`.

- [ ] **Step 5: Commit**

```bash
git add backend/app/jobs.py backend/tests/test_jobs.py
git commit -m "Add job orchestration with pending/done file-based state

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 5: FastAPI endpoint

**Files:**
- Create: `backend/app/main.py`
- Test: `backend/tests/test_main.py`

**Interfaces:**
- Consumes: `load_settings` (Task 1); `DownloadError` (Task 2); `TranscriptionError` (Task 3); `JobRequest`, `JobAlreadyExists`, `check_new_job`, `process_job` (Task 4).
- Produces: `app` (FastAPI instance) with `POST /jobs` accepting `{url, description, creator}`, returning `202 {status: "queued", video_id}` / `409` (already queued) / `422` (invalid payload or download metadata failure).

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_main.py`:

```python
from fastapi.testclient import TestClient

from app import main as main_module
from app.downloader import DownloadError
from app.jobs import JobAlreadyExists


def _client():
    return TestClient(main_module.app)


def test_create_job_returns_202_and_schedules_processing(monkeypatch):
    monkeypatch.setattr(main_module, "check_new_job", lambda url, settings: "12345")
    calls = []
    monkeypatch.setattr(
        main_module,
        "process_job",
        lambda video_id, request, settings: calls.append((video_id, request.url)),
    )

    response = _client().post(
        "/jobs",
        json={"url": "https://www.tiktok.com/@chef/video/12345", "description": "d", "creator": "@chef"},
    )

    assert response.status_code == 202
    assert response.json() == {"status": "queued", "video_id": "12345"}
    assert calls == [("12345", "https://www.tiktok.com/@chef/video/12345")]


def test_create_job_returns_409_when_already_queued(monkeypatch):
    def _raise(url, settings):
        raise JobAlreadyExists("12345")

    monkeypatch.setattr(main_module, "check_new_job", _raise)

    response = _client().post(
        "/jobs",
        json={"url": "https://www.tiktok.com/@chef/video/12345", "description": "d", "creator": "@chef"},
    )

    assert response.status_code == 409


def test_create_job_returns_422_on_download_error(monkeypatch):
    def _raise(url, settings):
        raise DownloadError("could not fetch metadata")

    monkeypatch.setattr(main_module, "check_new_job", _raise)

    response = _client().post(
        "/jobs",
        json={"url": "https://www.tiktok.com/@chef/video/12345", "description": "d", "creator": "@chef"},
    )

    assert response.status_code == 422


def test_create_job_rejects_empty_fields():
    response = _client().post(
        "/jobs",
        json={"url": "", "description": "d", "creator": "@chef"},
    )
    assert response.status_code == 422


def test_create_job_logs_background_failure_without_failing_request(monkeypatch, caplog):
    monkeypatch.setattr(main_module, "check_new_job", lambda url, settings: "12345")

    def _raise(video_id, request, settings):
        raise DownloadError("download failed mid-pipeline")

    monkeypatch.setattr(main_module, "process_job", _raise)

    with caplog.at_level("ERROR"):
        response = _client().post(
            "/jobs",
            json={"url": "https://www.tiktok.com/@chef/video/12345", "description": "d", "creator": "@chef"},
        )

    assert response.status_code == 202
    assert "job 12345 failed" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
pytest tests/test_main.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.main'`.

- [ ] **Step 3: Implement `backend/app/main.py`**

```python
from __future__ import annotations

import logging

from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import load_settings
from .downloader import DownloadError
from .jobs import JobAlreadyExists, JobRequest, check_new_job, process_job
from .transcriber import TranscriptionError

logger = logging.getLogger("tiktok_recipe_backend")

app = FastAPI()
settings = load_settings()


class JobPayload(BaseModel):
    url: str = Field(min_length=1)
    description: str = Field(min_length=1)
    creator: str = Field(min_length=1)


@app.post("/jobs", status_code=202)
def create_job(payload: JobPayload, background_tasks: BackgroundTasks):
    request = JobRequest(url=payload.url, description=payload.description, creator=payload.creator)
    try:
        video_id = check_new_job(request.url, settings)
    except JobAlreadyExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DownloadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    def run_job() -> None:
        try:
            process_job(video_id, request, settings)
        except (DownloadError, TranscriptionError) as exc:
            logger.error("job %s failed: %s", video_id, exc)

    background_tasks.add_task(run_job)
    return {"status": "queued", "video_id": video_id}
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
pytest tests/test_main.py -v
```

Expected: `5 passed`.

- [ ] **Step 5: Run the full backend test suite**

```bash
pytest -v
```

Expected: all tests across `test_config.py`, `test_downloader.py`, `test_transcriber.py`, `test_jobs.py`, `test_main.py` pass (26 total).

- [ ] **Step 6: Commit**

```bash
git add backend/app/main.py backend/tests/test_main.py
git commit -m "Add POST /jobs FastAPI endpoint

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 6: Browser extension

**Files:**
- Create: `extension/manifest.json`
- Create: `extension/background.js`

**Interfaces:**
- Consumes: the running backend's contract from Task 5 — `POST http://localhost:5000/jobs` with JSON body `{url, description, creator}`, expects `202`/`409`/`422`.
- Produces: a loadable unpacked Chrome/Firefox extension with one toolbar action.

- [ ] **Step 1: Create `extension/manifest.json`**

```json
{
  "manifest_version": 3,
  "name": "TikTok Recipe Extractor",
  "version": "0.1.0",
  "description": "Queue the TikTok video you're watching for local recipe extraction into Obsidian.",
  "permissions": ["activeTab", "scripting"],
  "host_permissions": ["http://localhost:5000/*"],
  "background": { "service_worker": "background.js" },
  "action": { "default_title": "Extract Recipe" }
}
```

- [ ] **Step 2: Create `extension/background.js`**

```javascript
const BACKEND_URL = "http://localhost:5000/jobs";
const BADGE_CLEAR_DELAY_MS = 3000;

function scrapeTikTokPage() {
  // Runs in the page context via chrome.scripting.executeScript.
  // TikTok's markup uses these data-e2e attributes as of 2026; if scraping
  // starts returning empty description/creator, inspect the page (right
  // click the caption -> Inspect) to find the current attribute names and
  // update the selectors below.
  const url = location.href;
  const descriptionEl = document.querySelector(
    '[data-e2e="browse-video-desc"], [data-e2e="video-desc"]'
  );
  const description = descriptionEl ? descriptionEl.innerText.trim() : "";
  const creatorEl = document.querySelector(
    '[data-e2e="browse-username"], [data-e2e="video-author-uniqueid"]'
  );
  const creator = creatorEl ? creatorEl.innerText.trim() : "";
  return { url, description, creator };
}

async function setBadge(text, color) {
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
  setTimeout(() => chrome.action.setBadgeText({ text: "" }), BADGE_CLEAR_DELAY_MS);
}

chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.url || !tab.url.includes("tiktok.com/") || !tab.url.includes("/video/")) {
    await setBadge("✗", "#cc0000");
    return;
  }

  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: scrapeTikTokPage,
    });
    if (!result || !result.url) {
      throw new Error("scrape returned no url");
    }

    const response = await fetch(BACKEND_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(result),
    });
    if (!response.ok) {
      throw new Error(`backend responded ${response.status}`);
    }

    await setBadge("✓", "#2e7d32");
  } catch (err) {
    console.error("TikTok Recipe Extractor:", err);
    await setBadge("✗", "#cc0000");
  }
});
```

- [ ] **Step 3: Manual verification — happy path**

```bash
cd backend
source .venv/Scripts/activate
uvicorn app.main:app --host 0.0.0.0 --port 5000
```

In Chrome: go to `chrome://extensions`, enable Developer mode, click "Load unpacked", select the `extension/` folder. Navigate to a real TikTok video URL (`https://www.tiktok.com/@<creator>/video/<id>`). Click the extension's toolbar icon.

Expected: badge briefly shows a green ✓. In the backend terminal, request logs appear. After transcription finishes (may take a while depending on video length and the configured Whisper model), a file appears at `PENDING_DIR/<video_id>.json` containing a non-empty `transcript`.

If the badge shows empty description/creator in the written job file, use "Inspect views: service worker" on the `chrome://extensions` page to check `console.error` output, and re-check the `data-e2e` selectors in Step 2 against the live page's current markup.

- [ ] **Step 4: Manual verification — error paths**

- Stop the backend, click the extension icon on a TikTok video page → expect a red ✗ badge (fetch fails, unreachable).
- Restart the backend, click the icon on a non-TikTok tab (e.g. a search results page, or a different site) → expect an immediate red ✗ badge with no network call made.

- [ ] **Step 5: Commit**

```bash
git add extension/
git commit -m "Add browser extension for queuing TikTok videos

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```

---

### Task 7: Recipe synthesis skill

**Files:**
- Create: `.claude/skills/synthesize-recipes/SKILL.md`

**Interfaces:**
- Consumes: job files at `pending/<video_id>.json` with the shape produced by Task 4's `write_pending_job` (`video_id`, `source_url`, `creator`, `description`, `transcript`, `created_at`).
- Produces: markdown files at `<vault>/recipes/<slug>.md`; moves each processed job file from `pending/` to `done/`.

- [ ] **Step 1: Create `.claude/skills/synthesize-recipes/SKILL.md`**

```markdown
---
name: synthesize-recipes
description: Turn queued TikTok transcripts + descriptions in pending/ into original, structured recipes written to the Obsidian vault. Use when the user asks to process, synthesize, or extract queued TikTok recipes, or runs /synthesize-recipes.
---

# Synthesize Recipes

Process every queued job in `pending/` into a finished recipe markdown file in the Obsidian vault, then move each processed job to `done/`.

## Steps

1. List every `*.json` file in `pending/`. If there are none, say so and stop.
2. For each job file, in any order:
   a. Read the JSON. It has `video_id`, `source_url`, `creator`, `description`, `transcript`, `created_at`.
   b. **Clean the inputs before extracting anything.** Both `description` and `transcript` are noisy real-world text:
      - `description` mixes real recipe content with hashtags (`#fyp`, `#foodtiktok`, ...), emojis, calls-to-action ("follow for more", "link in bio", "comment your favorite"), and captions unrelated to the recipe. Discard all of that; keep only sentences/fragments that name ingredients, quantities, steps, or preparation tips.
      - `transcript` mixes recipe narration with filler speech ("um", "so guys"), tangents, and sponsor/brand mentions. Discard all of that; keep only the parts that describe what's being made or how.
      - If, after cleaning, there isn't enough content in either field to identify a real recipe, skip this job (leave its file in `pending/`), print a one-line warning naming the `video_id`, and move on to the next job.
   c. From the cleaned content, synthesize an **original, transformed** recipe (in your own words — not a copy of the transcript or description) as this structure:
      - `name`: short recipe title
      - `description`: one or two sentence summary
      - `recipeIngredient`: list of ingredient strings, each with quantity where known (e.g. "2 cups flour")
      - `recipeInstructions`: ordered list of step strings, rewritten as clear, original instructions
      - `recipeYield`: servings, if inferable, else omit
      - `prepTime` / `cookTime` / `totalTime`: ISO 8601 durations (e.g. "PT15M"), only if inferable from the content; omit fields you can't reasonably infer rather than guessing
   d. Render the structure as markdown:

      ```markdown
      # {name}

      **Source:** [{creator} on TikTok]({source_url})

      {description}

      ## Ingredients

      - {ingredient 1}
      - {ingredient 2}

      ## Steps

      1. {step 1}
      2. {step 2}

      ## Notes

      {1-3 sentences, in your own words, with any useful tips drawn from the transcript/description — e.g. substitutions mentioned, texture cues, timing warnings}

      ---
      *Extracted and adapted from a TikTok video by {creator}. [Original video]({source_url})*
      ```

      Omit the `## Notes` section entirely if there's nothing genuinely useful to add beyond the ingredients/steps.
   e. Derive a filename slug from `name` (lowercase, spaces to hyphens, strip punctuation), and write the markdown to `<vault>/recipes/<slug>.md`. If a file with that slug already exists, append `-<video_id>` to disambiguate rather than overwriting.
   f. Move the job file from `pending/<video_id>.json` to `done/<video_id>.json`.
3. After processing every job, report a short summary: how many recipes were written, and which (if any) were skipped and why.

## Notes for this skill

- Never reproduce the TikTok description or transcript verbatim in the output — the point is a transformed, original recipe with attribution, not a copy.
- Always include the source link and creator attribution; never omit it.
- `pending/`, `done/`, and the vault's `recipes/` folder paths come from the backend's configured directories (see `backend/.env`). Ask the user for these paths if they aren't obvious from the project.
```

- [ ] **Step 2: Manual verification — fixture run**

Create a fixture pending job to verify the skill end-to-end without needing a real backend run:

```bash
mkdir -p pending done vault/recipes
cat > pending/9999999999.json <<'EOF'
{
  "video_id": "9999999999",
  "source_url": "https://www.tiktok.com/@testchef/video/9999999999",
  "creator": "@testchef",
  "description": "the best 15 minute garlic butter pasta!! #fyp #pasta #easyrecipes follow for more!! you need: spaghetti, butter, garlic, parmesan, parsley",
  "transcript": "okay so guys today we're making my favorite pasta, um, so first you boil your spaghetti according to package directions, while that's going melt like four tablespoons of butter in a pan with a ton of minced garlic, cook that till it's fragrant, then toss the drained pasta right in with some parmesan and fresh parsley, season with salt and pepper and that's it, so good, let me know if you guys make this",
  "created_at": "2026-09-05T14:00:00Z"
}
EOF
```

In a Claude Code session in this project, invoke the skill (e.g. `/synthesize-recipes` or ask Claude to run the `synthesize-recipes` skill), pointing it at the `pending/`, `done/`, and `vault/` folders just created if it asks.

Expected: `vault/recipes/garlic-butter-pasta.md` (or similarly-slugged) is created with original (not copy-pasted) ingredients/steps, the hashtags and "follow for more"/"let me know if you guys make this" filler are absent from the output, source attribution links back to the TikTok URL, and `pending/9999999999.json` has moved to `done/9999999999.json`.

- [ ] **Step 3: Clean up the fixture and commit**

```bash
rm -rf pending done vault
git add .claude/skills/synthesize-recipes/SKILL.md
git commit -m "Add synthesize-recipes Claude Code skill

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_EXAMPLE00000000000000000"
```
