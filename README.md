# Job Email Agent

A screenshot-first job application workspace. Upload multiple job-post screenshots; the backend stores each file, queues it independently, extracts structured job information with a vision model, and generates a truthful email draft using your candidate profile.

## Current MVP

- Multi-file screenshot upload (PNG, JPG, WEBP; 12 MB/file)
- SQLite-backed screenshot inbox with duplicate-file detection
- Individual processing lifecycle and status tracking
- Anthropic vision extraction (model configured by you)
- Email draft generation grounded in `profile.md`
- Dashboard for queue status and draft inspection
- Autopilot preference control, with live delivery deliberately disabled in this first build

## Requirements

Python 3.10+. An Anthropic API key and a model identifier available to your account are required for AI processing. No API key is needed to start the dashboard and test uploads, but processing will show a configuration error until credentials are set.

## Run locally (Windows PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set ANTHROPIC_API_KEY and CLAUDE_MODEL
uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000. Upload multiple screenshots from the Screenshot Inbox.

## Run locally (macOS/Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env
uvicorn backend.main:app --reload
```

## Candidate profile

Update `profile.md` with accurate candidate details. The email writer is instructed not to invent qualifications. Placeholders should be replaced before using generated drafts.

## Processing statuses

`QUEUED → EXTRACTING → GENERATING → READY`

Other terminal states: `DUPLICATE`, `NEEDS_REVIEW`, `SKIPPED`, `FAILED`.

Unclear recruiter addresses are not guessed. Website-only applications are marked skipped rather than being represented as completed.

## Important delivery limitation

This initial production-upgrade branch does **not** send real email. The Autopilot switch records a preference only. Gmail OAuth, account-level authorization, duplicate-job checks, per-plan quotas, recipient validation, daily caps, idempotent delivery and a kill switch must be implemented and tested before enabling automatic delivery. Keep real sending disabled while validating the extraction and drafts.

## Privacy

Uploads and the SQLite database are stored locally under `data/`, which is gitignored. Never commit `.env`, Google credentials, OAuth tokens, candidate resumes or job screenshots. In a multi-user deployment, replace local storage with private per-user object storage and enforce ownership checks on every API route.

## API

- `GET /api/health`
- `POST /api/screenshots` (multipart field: `files`, repeatable)
- `GET /api/jobs`
- `GET /api/jobs/{job_id}`
- `POST /api/jobs/{job_id}/retry`
- `GET /api/automation`
- `POST /api/automation` (form field: `enabled`)

## Roadmap

1. Complete screenshot extraction and queue tests.
2. Add resume profiles and deterministic job/resume matching.
3. Implement Gmail OAuth and guarded delivery with explicit account policy.
4. Add multi-user authentication, PostgreSQL, private object storage and background workers.
5. Add subscription enforcement, Razorpay webhooks, marketing website and deployment.
