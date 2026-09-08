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


def test_update_survives_replace_failure_without_corrupting_registry(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    status.update("11111", settings, stage="queued")

    original = (settings.status_dir / "registry.json").read_text(encoding="utf-8")

    def _fail_replace(self, target):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", _fail_replace)

    with pytest.raises(OSError):
        status.update("11111", settings, stage="downloading")

    assert (settings.status_dir / "registry.json").read_text(encoding="utf-8") == original


def test_list_jobs_sorted_newest_first(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="queued", created_at="2026-09-06T10:00:00Z")
    status.update("2", settings, stage="queued", created_at="2026-09-06T10:05:00Z")

    jobs = status.list_jobs(settings)

    assert [job["video_id"] for job in jobs] == ["2", "1"]


def test_render_log_table_empty_registry():
    table = status.render_log_table({})
    lines = table.splitlines()
    assert lines[0].startswith("| Date |")
    assert len(lines) == 2


def test_render_log_table_shows_done_failed_and_synthesized():
    registry = {
        "1": {
            "video_id": "1", "creator": "@chef", "source_url": "https://tiktok.com/@chef/video/1",
            "stage": "done", "created_at": "2026-09-06T10:00:00Z",
            "synthesized": True, "recipe_path": "recipes/pasta.md",
        },
        "2": {
            "video_id": "2", "creator": "@baker", "source_url": "https://tiktok.com/@baker/video/2",
            "stage": "failed", "created_at": "2026-09-06T09:40:00Z", "error": "download error",
            "synthesized": False,
        },
    }

    table = status.render_log_table(registry)

    assert "✅ Done" in table
    assert "[Recipe](recipes/pasta.md)" in table
    assert "❌ Failed: download error" in table
    assert "@baker" in table


def test_render_log_table_shows_queued_for_transcription():
    registry = {
        "3": {
            "video_id": "3", "creator": "@baker", "source_url": "https://tiktok.com/@baker/video/3",
            "stage": "queued_for_transcription", "created_at": "2026-09-06T11:00:00Z",
            "synthesized": False,
        },
    }

    table = status.render_log_table(registry)

    assert "⏸️ Waiting to transcribe" in table


def test_update_writes_log_table_to_vault(tmp_path):
    settings = _settings(tmp_path)

    status.update("1", settings, stage="queued", creator="@chef", source_url="https://tiktok.com/@chef/video/1")

    table_path = settings.obsidian_vault_path / "FoodTok Recipe Log.md"
    assert table_path.exists()
    assert "@chef" in table_path.read_text(encoding="utf-8")


def test_write_log_table_swallows_oserror(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(
        status, "render_log_table", lambda registry: (_ for _ in ()).throw(OSError("boom"))
    )

    status._write_log_table({}, settings)  # must not raise


def test_render_log_table_sanitizes_multiline_error():
    registry = {
        "4": {
            "video_id": "4", "creator": "@chef", "source_url": "https://tiktok.com/@chef/video/4",
            "stage": "failed", "created_at": "2026-09-06T12:00:00Z",
            "error": "ffmpeg failed\nsome multi-line\nstderr | with a pipe too",
            "synthesized": False,
        },
    }

    table = status.render_log_table(registry)

    assert "\n" not in table.split("| 2026-09-06 12:00")[1].split("\n")[0]
    assert "\\|" in table or "with a pipe too" in table
    lines = table.splitlines()
    assert len(lines) == 3  # header, separator, one job row — no extra rows from embedded newlines


def test_render_log_table_escapes_pipe_in_creator_field():
    registry = {
        "1": {
            "video_id": "1", "creator": "@chef | evil", "source_url": "https://tiktok.com/@chef/video/1",
            "stage": "queued", "created_at": "2026-09-06T10:00:00Z", "synthesized": False,
        },
    }

    table = status.render_log_table(registry)
    lines = table.splitlines()

    assert len(lines) == 3  # header, separator, one job row — a raw "|" would split into extra cells
    assert "@chef \\| evil" in table


def test_render_log_table_wraps_url_with_parens_in_angle_brackets():
    registry = {
        "1": {
            "video_id": "1", "creator": "@chef",
            "source_url": "https://tiktok.com/@chef/video/1?x=(evil)",
            "stage": "queued", "created_at": "2026-09-06T10:00:00Z", "synthesized": False,
        },
    }

    table = status.render_log_table(registry)

    assert "[link](<https://tiktok.com/@chef/video/1?x=(evil)>)" in table


def test_mark_synthesized_rejects_absolute_recipe_path(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="done")

    with pytest.raises(ValueError):
        status.mark_synthesized("1", "/etc/passwd", settings)


def test_mark_synthesized_rejects_recipe_path_escaping_recipes_dir(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="done")

    with pytest.raises(ValueError):
        status.mark_synthesized("1", "../outside.md", settings)


def test_mark_synthesized_sets_fields(tmp_path):
    settings = _settings(tmp_path)
    status.update("1", settings, stage="done")

    entry = status.mark_synthesized("1", "recipes/pasta.md", settings)

    assert entry["synthesized"] is True
    assert entry["recipe_path"] == "recipes/pasta.md"


def test_main_requires_mark_synthesized_command(capsys):
    exit_code = status._main(["bogus"])
    assert exit_code == 1
    assert "usage" in capsys.readouterr().err


def test_main_invokes_mark_synthesized(monkeypatch, tmp_path):
    settings = _settings(tmp_path)
    monkeypatch.setattr(status, "load_settings", lambda: settings)

    exit_code = status._main(["mark_synthesized", "1", "recipes/pasta.md"])

    assert exit_code == 0
    assert status._read_registry(settings)["1"]["recipe_path"] == "recipes/pasta.md"
