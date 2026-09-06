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

    def transcribe(self, audio_path, **kwargs):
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


def test_extract_audio_raises_when_ffmpeg_missing(monkeypatch, tmp_path):
    video_path = tmp_path / "12345.mp4"
    video_path.write_bytes(b"fake video")

    def _raise_not_found(cmd, capture_output, text):
        raise FileNotFoundError("ffmpeg not found")

    monkeypatch.setattr(transcriber.subprocess, "run", _raise_not_found)

    with pytest.raises(TranscriptionError):
        extract_audio(video_path)


def test_transcribe_raises_when_model_fails_to_load(monkeypatch, tmp_path):
    transcriber._model_cache.clear()
    audio_path = tmp_path / "12345.wav"
    audio_path.write_bytes(b"fake wav")

    class _BrokenModel:
        def __init__(self, model_size, device, compute_type):
            raise RuntimeError("model files missing")

    monkeypatch.setattr(transcriber, "WhisperModel", _BrokenModel)

    with pytest.raises(TranscriptionError):
        transcribe(audio_path, "small", "cpu", "int8")


def test_transcribe_raises_when_transcription_fails(monkeypatch, tmp_path):
    transcriber._model_cache.clear()
    audio_path = tmp_path / "12345.wav"
    audio_path.write_bytes(b"fake wav")

    class _FailingModel(_FakeWhisperModel):
        def transcribe(self, audio_path, **kwargs):
            raise RuntimeError("corrupt audio")

    monkeypatch.setattr(transcriber, "WhisperModel", _FailingModel)

    with pytest.raises(TranscriptionError):
        transcribe(audio_path, "small", "cpu", "int8")
