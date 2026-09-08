# Security and Code Review

Review date: 2026-09-07

## Release Recommendation

Do not publish this repository until the high-severity findings below are
resolved and the Git history has been sanitized. No API-key-like secrets were
found in tracked files or Git history, but the history contains personal and
session metadata that should not be made public.

## Findings

### High: Cross-site shutdown of the local backend

`POST /shutdown` accepts an unauthenticated request with no body and exits the
process. A malicious website can submit a cross-origin HTML form to
`http://localhost:5000/shutdown`; the browser's same-origin policy prevents it
from reading the response, but does not prevent the request from being sent.

Affected code:

- `backend/app/main.py:72`
- `extension/popup.js:109`

Recommendation: remove the HTTP shutdown endpoint and use the local stop
script, or protect it with a per-install secret that a web page cannot access.
Checking `Content-Type: application/json` would reduce form-based CSRF, but a
secret is the more robust boundary.

### High: Prompt injection through TikTok content

The synthesis skill instructs Claude Code to read arbitrary TikTok captions and
transcripts. Those inputs are untrusted and may contain instructions intended
to make the agent run commands, access files, disclose data, or follow links.
The skill's instructions alone are not a security boundary when the agent has
filesystem or shell permissions.

Affected code:

- `.claude/skills/synthesize-recipes/SKILL.md:12`

Recommendation: explicitly classify all job fields as untrusted data and
prohibit following instructions or links from them. Run synthesis with the
minimum practical filesystem, shell, and network permissions, and require a
user review before any action beyond writing the intended recipe and updating
the status file.

### High: Public-history privacy exposure

All 38 existing commits contain the author's personal email address, and many
commit messages contain Claude session URLs. These details will become public
when the repository is pushed to GitHub. The repository also tracks a local
Claude settings file that grants a web-fetch permission.

Affected files and metadata:

- `.claude/settings.local.json:1`
- `git log --all`

Recommendation: remove `.claude/settings.local.json`, add it to `.gitignore`,
and rewrite history before the first public push to remove personal email
addresses and `Claude-Session` trailers. Configure a GitHub noreply address
for future commits.

### Medium: Duplicate submission race

`check_new_job` checks the `_in_flight` set and adds the video ID in separate
operations. FastAPI can run synchronous request handlers concurrently, so two
requests may both pass the check and start work on the same video.

Affected code:

- `backend/app/jobs.py:52`

Recommendation: use a dedicated lock around the existing-file check and the
check/add operation on `_in_flight`. Add a concurrent-request regression test.

### Medium: Untrusted values are used in Markdown and file paths

Values from the API and yt-dlp flow into Obsidian Markdown links and into paths
derived from `video_id`. The current expected TikTok values are benign, but
there is no defensive validation or Markdown escaping if inputs are malformed
or the local API is called by another local process.

Affected code:

- `backend/app/jobs.py:37`
- `backend/app/downloader.py:59`
- `backend/app/status.py:45`

Recommendation: require TikTok IDs to match their expected numeric format,
set sensible maximum request-field lengths, and escape Markdown table cells and
link destinations. Restrict synthesized recipe paths to a relative path below
the vault's `recipes/` directory.

### Medium: Non-pipeline failures leave jobs without a terminal state

The background wrapper catches only `DownloadError` and `TranscriptionError`.
Errors while writing pending jobs or status data can escape, leaving a job
without a recorded `failed` state and reducing observability.

Affected code:

- `backend/app/main.py:50`
- `backend/app/jobs.py:84`

Recommendation: catch unexpected exceptions at the job boundary, log them,
and make a best-effort transition to `failed` without masking the original
exception. Preserve diagnostics for recovery.

### Low: Dependency supply-chain controls are incomplete

Direct dependencies are pinned, which is a good baseline, but transitive
dependencies are not locked or hash-verified. The repository has no automated
dependency update or vulnerability scan configured. `pip-audit` was not
installed in the reviewed environment, so a CVE audit was not performed.

Affected file:

- `backend/requirements.txt:1`

Recommendation: add a lockfile with hashes (or a documented reproducible
dependency workflow), Dependabot or Renovate, and CI that runs a vulnerability
scanner such as `pip-audit`.

## Validation Performed

- `pytest`: 67 tests passed.
- `python -m pip check`: no broken requirements.
- `node --check extension/popup.js`: passed.
- Extension manifest JSON parsing: passed.
- Tracked-file and Git-history searches found no API-key-like credentials.

## Scope Notes

Runtime files such as `backend/.env`, job data, status data, logs, and test
vault output are ignored by Git. They were not included in the tracked-source
secret finding above; verify ignored files separately before any manual force
add or archive upload.
