# FoodTok Recipe Extractor

A local pipeline that turns a TikTok recipe video into an original,
structured recipe in your Obsidian vault. A browser extension queues the
video you're watching, a local backend downloads and transcribes it, and a
Claude Code skill synthesizes the final recipe — in your own Claude
subscription, not a metered cloud API call.

> **Not affiliated with, endorsed by, or sponsored by TikTok.** "TikTok" is
> a trademark of its respective owner, referenced here only to describe
> what this tool interoperates with. You are responsible for complying with
> TikTok's Terms of Service and applicable law in your jurisdiction when
> using this tool. This project is for personal, educational use — it
> downloads video locally to extract a transcript and deletes it after
> processing; it does not host, redistribute, or republish TikTok content.

## How it works

```
extension/  →  backend (download + transcribe)  →  synthesize-recipes skill  →  <vault>/recipes/*.md
```

1. On a TikTok video page, click the extension icon and "Queue this video".
2. The local backend downloads the video, extracts audio, and transcribes
   it with Whisper.
3. Run the `synthesize-recipes` Claude Code skill to turn the cleaned
   transcript + description into an original recipe, written to your
   Obsidian vault with attribution and a link back to the source video.

See [`CLAUDE.md`](CLAUDE.md) for the full architecture and
[`backend/README.md`](backend/README.md) for backend setup details.

## Install

1. **Backend** — see [`backend/README.md`](backend/README.md) (Windows and
   macOS setup, ffmpeg, Python venv, first-run vault configuration).
2. **Extension** — load `extension/` unpacked in Chrome:
   `chrome://extensions` → enable Developer mode → "Load unpacked" → select
   the `extension/` folder.
3. **Recipe synthesis** — run `/synthesize-recipes` in Claude Code from
   this repo once videos are queued.

## Credits

Built on top of these open-source projects:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense) — video download,
  with the `curl-cffi` extra for browser impersonation
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT) and the
  [Whisper](https://github.com/openai/whisper) model (MIT) — transcription
- [FastAPI](https://github.com/tiangolo/fastapi) (MIT) — backend HTTP API
- [uvicorn](https://github.com/encode/uvicorn) (BSD-3-Clause) — ASGI server
- [pydantic](https://github.com/pydantic/pydantic) (MIT) — request validation
- [python-dotenv](https://github.com/theskumar/python-dotenv) (BSD-3-Clause) — `.env` loading
- [httpx](https://github.com/encode/httpx) / [requests](https://github.com/psf/requests) (BSD-3-Clause / Apache-2.0) — HTTP clients
- [pytest](https://github.com/pytest-dev/pytest) (MIT) — testing, dev only

Recipe synthesis itself runs on the user's own [Claude](https://claude.ai)
subscription via Claude Code, not a bundled API key.

## License

[MIT](LICENSE).
