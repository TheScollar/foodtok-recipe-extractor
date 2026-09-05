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
