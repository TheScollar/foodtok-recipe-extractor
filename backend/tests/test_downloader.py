from pathlib import Path

import pytest

from app import downloader
from app.downloader import DownloadError, download_video, fetch_video_id


class _FakeYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        return {"id": "12345"}

    def download(self, urls):
        return None


def test_fetch_video_id_returns_id(monkeypatch):
    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FakeYDL)
    assert fetch_video_id("https://www.tiktok.com/@chef/video/12345") == "12345"


def test_fetch_video_id_rejects_non_numeric_id(monkeypatch):
    class _MaliciousIdYDL(_FakeYDL):
        def extract_info(self, url, download=False):
            return {"id": "../../etc/passwd"}

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _MaliciousIdYDL)
    with pytest.raises(DownloadError):
        fetch_video_id("https://www.tiktok.com/@chef/video/12345")


def test_fetch_video_id_raises_on_extract_failure(monkeypatch):
    class _FailingYDL(_FakeYDL):
        def extract_info(self, url, download=False):
            raise RuntimeError("network error")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FailingYDL)
    with pytest.raises(DownloadError):
        fetch_video_id("https://www.tiktok.com/@chef/video/12345")


def test_download_video_writes_file(monkeypatch, tmp_path):
    def _fake_download(self, urls):
        Path(self.opts["outtmpl"]).write_bytes(b"fake video bytes")

    monkeypatch.setattr(_FakeYDL, "download", _fake_download)
    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FakeYDL)

    result = download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert result == tmp_path / "12345" / "12345.mp4"
    assert result.read_bytes() == b"fake video bytes"


def test_download_video_reuses_existing_file(monkeypatch, tmp_path):
    dest_dir = tmp_path / "12345"
    dest_dir.mkdir()
    dest_path = dest_dir / "12345.mp4"
    dest_path.write_bytes(b"already downloaded")

    def _fail_if_called(opts):
        raise AssertionError("YoutubeDL should not be constructed when file already exists")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _fail_if_called)

    result = download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert result == dest_path
    assert result.read_bytes() == b"already downloaded"


def test_download_video_retries_tiktok_then_succeeds(monkeypatch, tmp_path):
    attempts = []

    class _FlakyYDL(_FakeYDL):
        def download(self, urls):
            attempts.append(1)
            if len(attempts) < 2:
                raise RuntimeError("unexpected response from webpage")
            Path(self.opts["outtmpl"]).write_bytes(b"video after retry")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FlakyYDL)
    monkeypatch.setattr(downloader.time, "sleep", lambda seconds: None)

    result = download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert len(attempts) == 2
    assert result.read_bytes() == b"video after retry"


def test_download_video_gives_up_on_non_retryable_error(monkeypatch, tmp_path):
    class _BrokenYDL(_FakeYDL):
        def download(self, urls):
            raise RuntimeError("video unavailable")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _BrokenYDL)

    with pytest.raises(DownloadError):
        download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)


def test_download_video_retries_tiktok_exhausts_attempts_then_raises(monkeypatch, tmp_path):
    attempts = []

    class _AlwaysFlakyYDL(_FakeYDL):
        def download(self, urls):
            attempts.append(1)
            raise RuntimeError("unexpected response from webpage")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _AlwaysFlakyYDL)
    monkeypatch.setattr(downloader.time, "sleep", lambda seconds: None)

    with pytest.raises(DownloadError):
        download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert len(attempts) == 3


def test_download_video_raises_when_file_missing_after_reported_success(monkeypatch, tmp_path):
    attempts = []

    class _SilentlyFailingYDL(_FakeYDL):
        def download(self, urls):
            attempts.append(1)
            # yt-dlp reports success (no exception) but never writes the file

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _SilentlyFailingYDL)
    monkeypatch.setattr(downloader.time, "sleep", lambda seconds: None)

    with pytest.raises(DownloadError):
        download_video("https://www.tiktok.com/@chef/video/12345", "12345", tmp_path)

    assert len(attempts) == 1


def test_download_video_retries_short_link_tiktok_host(monkeypatch, tmp_path):
    attempts = []

    class _FlakyYDL(_FakeYDL):
        def download(self, urls):
            attempts.append(1)
            if len(attempts) < 2:
                raise RuntimeError("unexpected response from webpage")
            Path(self.opts["outtmpl"]).write_bytes(b"video after retry")

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FlakyYDL)
    monkeypatch.setattr(downloader.time, "sleep", lambda seconds: None)

    result = download_video("https://vm.tiktok.com/ZMabcdef/", "12345", tmp_path)

    assert len(attempts) == 2
    assert result.read_bytes() == b"video after retry"


def test_is_tiktok_rejects_lookalike_host():
    assert downloader._is_tiktok("https://faketiktok.com/x/video/1") is False


def test_is_tiktok_accepts_subdomain():
    assert downloader._is_tiktok("https://vm.tiktok.com/x") is True


def test_fetch_video_id_retries_tiktok_then_succeeds(monkeypatch):
    attempts = []

    class _FlakyInfoYDL(_FakeYDL):
        def extract_info(self, url, download=False):
            attempts.append(1)
            if len(attempts) < 2:
                raise RuntimeError("unexpected response from webpage")
            return {"id": "12345"}

    monkeypatch.setattr(downloader.yt_dlp, "YoutubeDL", _FlakyInfoYDL)
    monkeypatch.setattr(downloader.time, "sleep", lambda seconds: None)

    assert fetch_video_id("https://www.tiktok.com/@chef/video/12345") == "12345"
    assert len(attempts) == 2
