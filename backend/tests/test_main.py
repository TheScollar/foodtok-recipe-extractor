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


def test_create_job_rejects_oversized_description(monkeypatch):
    monkeypatch.setattr(main_module, "check_new_job", lambda url, settings: "12345")
    monkeypatch.setattr(main_module, "process_job", lambda video_id, request, settings: None)

    response = _client().post(
        "/jobs",
        json={
            "url": "https://www.tiktok.com/@chef/video/12345",
            "description": "x" * 20_000,
            "creator": "@chef",
        },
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


def test_create_job_marks_status_failed_on_unexpected_background_error(monkeypatch, caplog):
    monkeypatch.setattr(main_module, "check_new_job", lambda url, settings: "12345")

    def _raise(video_id, request, settings):
        raise OSError("disk full")

    monkeypatch.setattr(main_module, "process_job", _raise)
    calls = []
    monkeypatch.setattr(
        main_module.status,
        "update",
        lambda video_id, settings, **fields: calls.append((video_id, fields)),
    )

    with caplog.at_level("ERROR"):
        response = _client().post(
            "/jobs",
            json={"url": "https://www.tiktok.com/@chef/video/12345", "description": "d", "creator": "@chef"},
        )

    assert response.status_code == 202
    assert "job 12345 failed" in caplog.text
    assert calls == [("12345", {"stage": "failed", "error": "disk full"})]


def test_create_job_rejects_non_tiktok_url():
    response = _client().post(
        "/jobs",
        json={"url": "https://example.com/video/1", "description": "d", "creator": "@chef"},
    )
    assert response.status_code == 422


def test_create_job_accepts_tiktok_subdomain_url(monkeypatch):
    monkeypatch.setattr(main_module, "check_new_job", lambda url, settings: "12345")
    monkeypatch.setattr(main_module, "process_job", lambda video_id, request, settings: None)

    response = _client().post(
        "/jobs",
        json={"url": "https://vm.tiktok.com/ZMabcdef/", "description": "d", "creator": "@chef"},
    )
    assert response.status_code == 202


def test_list_jobs_returns_status_registry_entries(monkeypatch):
    fake_jobs = [
        {"video_id": "2", "stage": "done", "created_at": "2026-09-06T10:05:00Z"},
        {"video_id": "1", "stage": "queued", "created_at": "2026-09-06T10:00:00Z"},
    ]
    monkeypatch.setattr(main_module.status, "list_jobs", lambda settings: fake_jobs)

    response = _client().get("/jobs")

    assert response.status_code == 200
    assert response.json() == fake_jobs


class _ImmediateThread:
    """Fake threading.Thread that runs target() synchronously on start(),
    so tests don't race a real background thread."""

    def __init__(self, target, daemon=False):
        self.target = target
        self.daemon = daemon

    def start(self):
        self.target()


def test_shutdown_token_endpoint_returns_current_token():
    response = _client().get("/shutdown-token")

    assert response.status_code == 200
    assert response.json() == {"token": main_module._SHUTDOWN_TOKEN}


def test_shutdown_rejects_missing_token(monkeypatch):
    monkeypatch.setattr(main_module.threading, "Thread", _ImmediateThread)
    calls = []
    monkeypatch.setattr(main_module, "_delayed_exit", lambda: calls.append(True))

    response = _client().post("/shutdown")

    assert response.status_code == 403
    assert calls == []


def test_shutdown_rejects_wrong_token(monkeypatch):
    monkeypatch.setattr(main_module.threading, "Thread", _ImmediateThread)
    calls = []
    monkeypatch.setattr(main_module, "_delayed_exit", lambda: calls.append(True))

    response = _client().post("/shutdown", headers={"X-Shutdown-Token": "wrong"})

    assert response.status_code == 403
    assert calls == []


def test_shutdown_returns_stopping_and_triggers_delayed_exit(monkeypatch):
    monkeypatch.setattr(main_module.threading, "Thread", _ImmediateThread)
    calls = []
    monkeypatch.setattr(main_module, "_delayed_exit", lambda: calls.append(True))

    response = _client().post("/shutdown", headers={"X-Shutdown-Token": main_module._SHUTDOWN_TOKEN})

    assert response.status_code == 200
    assert response.json() == {"status": "stopping"}
    assert calls == [True]


def test_delayed_exit_sleeps_then_calls_os_exit(monkeypatch):
    sleep_calls = []
    monkeypatch.setattr(main_module.time, "sleep", lambda seconds: sleep_calls.append(seconds))
    exit_calls = []
    monkeypatch.setattr(main_module.os, "_exit", lambda code: exit_calls.append(code))

    main_module._delayed_exit()

    assert sleep_calls == [main_module._SHUTDOWN_DELAY_SECONDS]
    assert exit_calls == [0]
