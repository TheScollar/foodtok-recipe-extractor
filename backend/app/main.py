from __future__ import annotations

import logging
import os
import threading
import time
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from .config import load_settings
from .downloader import DownloadError
from .jobs import JobAlreadyExists, JobRequest, check_new_job, process_job
from .transcriber import TranscriptionError
from . import status

logger = logging.getLogger("tiktok_recipe_backend")

app = FastAPI()
settings = load_settings()

_SHUTDOWN_DELAY_SECONDS = 0.3


class JobPayload(BaseModel):
    url: str = Field(min_length=1)
    description: str = Field(min_length=1)
    creator: str = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def validate_tiktok_url(cls, value: str) -> str:
        netloc = urlparse(value).netloc.lower()
        if not (netloc == "tiktok.com" or netloc.endswith(".tiktok.com")):
            raise ValueError("url must be a TikTok URL")
        return value


@app.post("/jobs", status_code=202)
def create_job(payload: JobPayload, background_tasks: BackgroundTasks):
    request = JobRequest(url=payload.url, description=payload.description, creator=payload.creator)
    try:
        video_id = check_new_job(request, settings)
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


@app.get("/jobs")
def list_jobs():
    return status.list_jobs(settings)


def _delayed_exit() -> None:
    # Small delay so the HTTP response below reaches the client before the
    # process dies mid-write.
    time.sleep(_SHUTDOWN_DELAY_SECONDS)
    os._exit(0)


@app.post("/shutdown")
def shutdown():
    threading.Thread(target=_delayed_exit, daemon=True).start()
    return {"status": "stopping"}
