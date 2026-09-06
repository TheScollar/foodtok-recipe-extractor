import json
from pathlib import Path

import pytest

from app import status
from app.config import Settings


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


def test_read_registry_returns_empty_dict_when_missing(tmp_path):
    assert status._read_registry(_settings(tmp_path)) == {}


def test_update_creates_new_entry(tmp_path):
    settings = _settings(tmp_path)

    entry = status.update("12345", settings, stage="queued", creator="@chef")

    assert entry["video_id"] == "12345"
    assert entry["stage"] == "queued"
    assert entry["creator"] == "@chef"
    saved = json.loads((settings.status_dir / "registry.json").read_text())
    assert saved["12345"]["stage"] == "queued"


def test_update_merges_fields_into_existing_entry(tmp_path):
    settings = _settings(tmp_path)
    status.update("12345", settings, stage="queued", creator="@chef")

    entry = status.update("12345", settings, stage="downloading")

    assert entry["stage"] == "downloading"
    assert entry["creator"] == "@chef"


def test_update_sets_stage_updated_at_when_stage_given(tmp_path):
    entry = status.update("1", _settings(tmp_path), stage="queued")
    assert "stage_updated_at" in entry


def test_update_survives_write_failure_without_corrupting_registry(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    status.update("12345", settings, stage="queued")

    def _boom(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(status.Path, "write_text", _boom)

    with pytest.raises(OSError):
        status.update("12345", settings, stage="downloading")

    saved = json.loads((settings.status_dir / "registry.json").read_text())
    assert saved["12345"]["stage"] == "queued"


def test_list_jobs_sorted_newest_first(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="queued", created_at="2026-09-06T10:00:00Z")
    status.update("2", settings, stage="queued", created_at="2026-09-06T10:05:00Z")

    jobs = status.list_jobs(settings)

    assert [job["video_id"] for job in jobs] == ["2", "1"]
