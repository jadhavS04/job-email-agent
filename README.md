# Job Email Agent

A Gemini-powered, screenshot-first job application workspace. Upload multiple job-post screenshots; the backend stores each file, processes each screenshot independently, extracts structured job information with Gemini vision, and drafts a truthful application email using your candidate profile.

## Current MVP

- Multi-file screenshot upload (PNG, JPG, WEBP; configurable size limit)
- SQLite-backed screenshot inbox with duplicate-file detection
- Individual processing lifecycle and status tracking
- Google Gemini vision extraction and structured JSON output
- Email draft generation grounded in `profile.md`
- Model routing configuration: Free → Gemini Flash-Lite; paid tiers → Gemini Flash
- Dashboard for queue status and draft inspection
- Autopilot preference control, with live Gmail delivery deliberately disabled

## Gemini configuration

Create an API key in Google AI Studio and add it to `.env`:

```env
GEMINI_API_KEY=your_actual_gemini_api_key
GEMINI_FREE_MODEL=gemini-3.5-flash-lite
GEMINI_PAID_MODEL=gemini-3.8-flash
DEFAULT_PLAN=free
```

The model IDs above follow the product model-routing plan. Availability and quotas can depend on your Google AI Studio project. Change the values in `.env` if your account uses different currently available model IDs.

## Run locally (Windows PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and add GEMINI_API_KEY
uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000 and upload multiple screenshots. Check the active provider/model at `/api/model`.

## Candidate profile

Update `profile.md` with accurate candidate details. The email writer is instructed not to invent qualifications. Replace placeholders before using generated drafts.

## Processing statuses

`QUEUED → EXTRACTING → GENERATING → READY`

Other statuses: `DUPLICATE`, `NEEDS_REVIEW`, `SKIPPED`, `FAILED`.

Unclear recruiter addresses are not guessed. Website-only applications are marked skipped rather than being represented as completed.

## Model routing note

The local MVP defaults to the Free tier model. Paid-tier routing is configured but subscription entitlements are not yet connected; do not treat changing `DEFAULT_PLAN` as a production billing control. The server must enforce plan entitlements from a verified subscription record before public launch.

## Important delivery limitation

This branch does **not** send real email. The Autopilot switch records a preference only. Gmail OAuth, account-level authorization, duplicate-job checks, per-plan quotas, recipient validation, daily caps, idempotent delivery and a kill switch must be implemented and tested before enabling automatic delivery.

## Privacy

Uploads and the SQLite database are stored locally under `data/`, which is gitignored. Never commit `.env`, Google credentials, OAuth tokens, candidate resumes or job screenshots. In a multi-user deployment, replace local storage with private per-user object storage and enforce ownership checks on every API route.

## API

- `GET /api/health`
- `GET /api/model`
- `POST /api/screenshots` (multipart field: `files`, repeatable)
- `GET /api/jobs`
- `GET /api/jobs/{job_id}`
- `POST /api/jobs/{job_id}/retry`
- `GET /api/automation`
- `POST /api/automation` (form field: `enabled`)

## Roadmap

1. Complete screenshot extraction and queue tests.
2. Add resume profiles, deterministic job/resume matching, score and missing-skill analysis.
3. Implement Gmail OAuth and guarded delivery with explicit account policy.
4. Add multi-user authentication, PostgreSQL, private object storage and durable background workers.
5. Add subscription enforcement, Razorpay webhooks, marketing website and deployment.
