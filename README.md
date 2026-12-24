# Apliora AI — Intelligence in Action.

**Apliora AI** (`https://apliora.agenticdatalabs.in`), a product by **Agentic Data Labs** (`https://agenticdatalabs.in`), is an AI-powered career application workspace built with **FastAPI**, **React + Vite**, **Google Gemini**, **Per-User Gmail OAuth (`gmail.send`)**, **PDF Resume Matching**, **Neon PostgreSQL + Cloudflare R2**, and **Razorpay Billing**.

## Core Workflow

1. **Register / Sign in** (multi-user accounts with session tokens and password reset).
2. **Connect Gmail** via per-user OAuth (`https://www.googleapis.com/auth/gmail.send`, encrypted at rest).
3. **Upload PDF Resume(s)** and edit your **Candidate Profile**.
4. **Upload Job Screenshots** (PNG, JPG, WEBP; magic-byte validated).
5. **Gemini AI Router** extracts company, role, location, required skills, and recruiter email (without inventing emails), computes a **resume-match score** and **missing skills**, and drafts an editable application email.
6. **Review, Edit & Test Send**:
   - Edit extracted job details, subject, body, and attached resume.
   - Use **Test Send** to send a safe test email to `TEST_EMAIL_ADDRESS` (no attachment, keeps `DRY_RUN=true`).
7. **Approve & Send**: Explicitly approve each email before Gmail delivery, with duplicate-application protection and delivery attempt tracking.

## Quick Start (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
cd frontend
npm install
npm run build
cd ..
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Or double-click `setup_windows.bat` followed by `start_windows.bat`.

Open:
- App: `http://127.0.0.1:8000`
- Swagger API Docs: `http://127.0.0.1:8000/docs`

## Safety Defaults

Keep these settings during development and testing:

```env
DRY_RUN=true
AUTOPILOT_ENABLED=false
```

- `DRY_RUN=true` blocks live recruiter sending while still allowing `POST /api/jobs/{job_id}/test-send` to `TEST_EMAIL_ADDRESS`.
- `AUTOPILOT_ENABLED=false` ensures human approval is mandatory for every email.

## Subscription Plans & Model Routing

| Plan | Regular Price | Reward Price (5 screenshots) | Daily Limit | Period Limit | Resumes | AI Model Tier |
|---|---:|---:|---:|---:|---:|---|
| Free Starter | ₹0 | — | 5 | 20 / month | 1 | `GEMINI_FREE_MODEL` |
| Sprint Pass | ₹79 / 7 days | ₹49 | 15 | 45 / 7 days | 2 | `GEMINI_PAID_MODEL` |
| Job Seeker Pass | ₹149 / month | ₹99 | 20 | 150 / month | 3 | `GEMINI_PAID_MODEL` |
| Pro Career Agent | ₹349 / month | ₹249 | 40 | 500 / month | Unlimited | `GEMINI_PAID_MODEL` |

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Public Staging & Production Deployment (Render)

See [docs/RENDER_DEPLOYMENT.md](docs/RENDER_DEPLOYMENT.md) and [render.yaml](render.yaml) for Render PostgreSQL, persistent storage (`/var/data` or S3), Google OAuth Web client setup, Razorpay Test Mode webhooks, `/api/ready`, `/privacy`, `/terms`, and rollback steps.
