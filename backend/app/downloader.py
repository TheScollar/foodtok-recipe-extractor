from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp


class DownloadError(Exception):
    """Raised when a video's metadata or content cannot be downloaded."""


# TikTok video IDs are numeric. video_id is used to build filesystem paths
# (tmp_dir/<id>, pending/<id>.json, ...), so a malformed value from yt-dlp
# (or a local caller of the API) must never be allowed to reach a path join.
_VIDEO_ID_RE = re.compile(r"^[0-9]+$")


_RETRYABLE_ERROR_SNIPPETS = (
    "universal data for rehydration",
    "unexpected response from webpage",
)


def _is_tiktok(url: str) -> bool:
    netloc = urlparse(url).netloc.lower()
    return netloc == "tiktok.com" or netloc.endswith(".tiktok.com")


def _is_retryable(error: Exception) -> bool:
    message = str(error).lower()
    return any(snippet in message for snippet in _RETRYABLE_ERROR_SNIPPETS)


def _run_with_tiktok_retry(url, opts, action):
    """Run action(ydl) with the given yt-dlp opts, retrying on known TikTok
    transient errors up to 3 times for TikTok URLs (1 attempt otherwise)."""
    attempts = 3 if _is_tiktok(url) else 1
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return action(ydl)
        except DownloadError:
            raise
        except Exception as exc:
            last_error = exc
            if attempt < attempts and _is_retryable(exc):
                time.sleep(2)
                continue
            break
    raise DownloadError(f"yt-dlp failed for {url}: {last_error}") from last_error


def fetch_video_id(url: str) -> str:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    info = _run_with_tiktok_retry(url, opts, lambda ydl: ydl.extract_info(url, download=False))
    video_id = info.get("id") if info else None
    if not video_id or not _VIDEO_ID_RE.match(video_id):
        raise DownloadError(f"no valid video id found for {url}")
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

    def _do_download(ydl):
        ydl.download([url])
        if not dest_path.exists():
            raise DownloadError(f"yt-dlp reported success but {dest_path} is missing")

    _run_with_tiktok_retry(url, opts, _do_download)
    return dest_path
