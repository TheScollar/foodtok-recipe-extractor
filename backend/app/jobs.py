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
_in_flight_lock = threading.Lock()
_transcription_semaphore = threading.Semaphore(1)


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


def check_new_job(request: JobRequest, settings: Settings) -> str:
    video_id = fetch_video_id(request.url)
    with _in_flight_lock:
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


def process_job(video_id: str, request: JobRequest, settings: Settings) -> Path:
    try:
        try:
            status.update(
                video_id, settings, stage="downloading",
                creator=request.creator, description=request.description,
            )
            video_path = download_video(request.url, video_id, settings.tmp_dir)
            status.update(video_id, settings, stage="queued_for_transcription")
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
