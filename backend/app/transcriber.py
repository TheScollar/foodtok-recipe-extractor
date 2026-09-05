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
