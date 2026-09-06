import json
from pathlib import Path

import pytest

from app import jobs as jobs_module
from app.config import Settings
from app.downloader import DownloadError
from app.jobs import JobAlreadyExists, JobRequest, check_new_job, job_exists, process_job, write_pending_job


@pytest.fixture(autouse=True)
def _clear_in_flight():
    jobs_module._in_flight.clear()
    yield
    jobs_module._in_flight.clear()


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        whisper_model="small",
        whisper_device="cpu",
        whisper_compute_type="int8",
        pending_dir=tmp_path / "pending",
        done_dir=tmp_path / "done",
        obsidian_vault_path=tmp_path / "vault",
        tmp_dir=tmp_path / "tmp",
        status_dir=tmp_path / "status",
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
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")

    assert check_new_job(request, settings) == "12345"


def test_check_new_job_raises_when_already_queued(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    settings.pending_dir.mkdir(parents=True)
    (settings.pending_dir / "12345.json").write_text("{}")
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="d", creator="@chef")

    with pytest.raises(JobAlreadyExists):
        check_new_job(request, settings)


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


def test_process_job_keeps_files_when_write_pending_job_fails(monkeypatch, tmp_path):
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

    def _raise(video_id, request, transcript, settings):
        raise OSError("disk full")

    monkeypatch.setattr(jobs_module, "write_pending_job", _raise)

    with pytest.raises(OSError):
        process_job("12345", request, settings)

    assert video_path.exists()
    assert audio_path.exists()


def test_check_new_job_raises_when_in_flight(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "55555")
    jobs_module._in_flight.add("55555")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/55555", description="d", creator="@chef")

    with pytest.raises(JobAlreadyExists):
        check_new_job(request, settings)


def test_check_new_job_writes_queued_status(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(jobs_module, "fetch_video_id", lambda url: "12345")
    request = JobRequest(url="https://www.tiktok.com/@chef/video/12345", description="pasta", creator="@chef")

    check_new_job(request, settings)

    jobs = jobs_module.status.list_jobs(settings)
    assert jobs[0]["video_id"] == "12345"
    assert jobs[0]["stage"] == "queued"
    assert jobs[0]["creator"] == "@chef"
    assert jobs[0]["description"] == "pasta"


def test_process_job_clears_in_flight_after_success(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(url="https://www.tiktok.com/@chef/video/77777", description="d", creator="@chef")
    video_path = settings.tmp_dir / "77777" / "77777.mp4"
    video_path.parent.mkdir(parents=True)
    video_path.write_bytes(b"video")
    audio_path = video_path.with_suffix(".wav")
    audio_path.write_bytes(b"audio")

    monkeypatch.setattr(jobs_module, "download_video", lambda url, video_id, tmp_dir: video_path)
    monkeypatch.setattr(jobs_module, "extract_audio", lambda path: audio_path)
    monkeypatch.setattr(jobs_module, "transcribe", lambda path, model, device, compute: "transcript")

    jobs_module._in_flight.add("77777")
    process_job("77777", request, settings)

    assert "77777" not in jobs_module._in_flight


def test_process_job_clears_in_flight_after_failure(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    request = JobRequest(url="https://www.tiktok.com/@chef/video/88888", description="d", creator="@chef")

    def _raise(url, video_id, tmp_dir):
        raise DownloadError("boom")

    monkeypatch.setattr(jobs_module, "download_video", _raise)

    jobs_module._in_flight.add("88888")
    with pytest.raises(DownloadError):
        process_job("88888", request, settings)

    assert "88888" not in jobs_module._in_flight
