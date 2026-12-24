# Job Email Agent — Multi-User SaaS Workspace

An AI-powered job application assistant built with **FastAPI**, **React + Vite**, **Google Gemini**, **Per-User Gmail OAuth (`gmail.send`)**, **PDF Resume Matching**, and **Razorpay Test-Mode Billing**.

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

| Plan | Price | Daily Limit | Period Limit | Resumes | AI Model Tier |
|---|---:|---:|---:|---:|---|
| Free Starter | ₹0 | 5 | 150 / month | 1 | `GEMINI_FREE_MODEL` |
| Sprint Pass | ₹79 / 7 days (₹49 with earned reward) | 15 | 60 / pass | 2 | `GEMINI_PAID_MODEL` |
| Job Seeker Pass | ₹149 / month (₹99 with earned reward) | 30 | 400 / month | 3 | `GEMINI_PAID_MODEL` |
| Pro Career Agent | ₹349 / month (₹249 with earned reward) | 100 | 1,200 / month | Unlimited | `GEMINI_PAID_MODEL` |

## Earned reward

After five successfully completed screenshot-analysis pipelines, each account receives one unique reward code. The code is bound to the account ID, expires after seven days, and can be redeemed once on one paid plan. Failed processing attempts and duplicate screenshot uploads do not count. The password is never used as a reward identifier.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```


## Production deployment — Supabase

The app supports local SQLite/disk for development and Supabase PostgreSQL + private Supabase Storage for production.

1. Create a Supabase project and a **private** Storage bucket named `job-email-private`. Do not make it public.
2. In **Project Settings → Database**, copy the PostgreSQL connection string. Use the Session pooler for a long-running API server and retain TLS (`sslmode=require`).
3. In **Project Settings → API**, copy the project URL and service-role key. The service-role key is backend-only: never expose it to React, commit it, or share it in chat.
4. Configure the host with `DATABASE_URL`, `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=job-email-private`, and a stable `SECRET_KEY`.
5. Prepare the hosting service and configure all environment secrets, but keep the production service stopped or behind maintenance mode until data migration is complete.
6. Stop writes to the local app and back up `data/job_agent.sqlite3`, `data/resumes/`, and `uploads/`.
7. Run the migration utility as a one-off job in an environment that can access the local backup and Supabase: `python -m scripts.migrate_to_supabase`.
8. Start the production API only after migration completes. Startup creates/updates the app schema; authenticated API routes check the owning account before streaming files from the private bucket.
9. Validate accounts, jobs, applications, payment history, resume previews, screenshot previews, and cross-account access. Keep the local backup until validation is complete.

### Migration and operations

- The migration utility preserves user IDs and relational records. Existing PDFs and screenshots are uploaded to private object storage and database paths become `supabase://bucket/key` references.
- Pause uploads/processing during final migration. The migration is restartable for database rows (duplicate primary keys are skipped), but resolve failed file uploads before cutover.
- Keep the SQLite database and original folders as rollback backups.
- The service-role key bypasses Storage RLS; store it only in backend environment secrets. Never expose it through a `VITE_` variable.
- Enable automated database backups/PITR where available and periodically test a restore.
- Keep `SECRET_KEY` stable; changing it can make stored Gmail OAuth credentials undecryptable.
- Configure `APP_ENV=production`, HTTPS, OAuth redirect URI, Razorpay webhook URL, and existing Gemini/Gmail/Razorpay secrets in the hosting provider.
- Local Docker volumes are for development, not managed production storage.

### Production smoke test

Check `/api/health`, register a test account, upload a test PDF and screenshot, verify both previews, confirm a second account receives 404 for those files, and run the automated test suite before public launch.
