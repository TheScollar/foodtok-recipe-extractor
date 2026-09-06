from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import status
from .config import Settings
from .downloader import download_video, fetch_video_id
from .transcriber import extract_audio, transcribe

_in_flight: set[str] = set()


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
        video_path = download_video(request.url, video_id, settings.tmp_dir)
        audio_path = extract_audio(video_path)
        transcript = transcribe(
            audio_path, settings.whisper_model, settings.whisper_device, settings.whisper_compute_type
        )
        job_path = write_pending_job(video_id, request, transcript, settings)
        video_path.unlink(missing_ok=True)
        audio_path.unlink(missing_ok=True)
        return job_path
    finally:
        _in_flight.discard(video_id)
