# Job Email Agent

Turn job-post screenshots (or pasted text) into tailored application emails, review them in a
browser, then send them one by one from your Gmail, slowly and with a daily cap.

```
screenshots / text -> queue (SQLite) -> read post (Claude) -> write email (Claude)
                   -> validate (plain code) -> YOU review + approve -> rate-limited send (Gmail API)
```

Needs: Python 3.10+, Node 18+, an Anthropic API key, and (for real sending) a Google Cloud OAuth client.

## 1. Setup

```bash
# backend (from this folder)
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # then put your ANTHROPIC_API_KEY in .env

# frontend
cd frontend && npm install && cd ..
```

Then:
1. Open `profile.md` and replace every `<<FILL IN ...>>` line with real facts (the writer may only use what is in this file).
2. Put your resume PDF(s) in `resumes/` (for example an AI version and a data version).

## 2. Run

Terminal 1 (backend): `uvicorn backend.main:app --reload`
Terminal 2 (UI): `cd frontend && npm run dev` then open http://localhost:5173

Flow in the UI: drop screenshots -> **Draft emails** -> open each row, compare the **To** address with the
screenshot -> **Approve** -> **Send approved**.

`DRY_RUN=true` (the default) means "send" only simulates and marks rows "Test run done". Set
`DRY_RUN=false` in `.env` and restart the backend when you are ready to send for real.

## 3. Gmail setup (only needed for real sending and "Save to Gmail Drafts")

1. Go to console.cloud.google.com, create a project, and enable the **Gmail API**.
2. OAuth consent screen: choose External, fill the basics, and add your own Gmail address under **Test users**.
3. Credentials -> Create credentials -> OAuth client ID -> **Desktop app**. Download the JSON.
4. Save it in this folder as `credentials.json`.
5. Run `python -m backend.cli auth`. A browser opens; approve access. `token.json` is created.
   (Apps in testing mode may need this login repeated after about a week.)

The app asks only for the `gmail.compose` permission: it can create drafts and send, not read your inbox.
Start by testing with a second Gmail address of your own as the "recruiter".

## 4. Command line (same workflow without the UI)

```bash
python -m backend.cli ingest test_posts/sample_posts.txt   # or a folder of screenshots
python -m backend.cli process
python -m backend.cli list
python -m backend.cli approve --all
python -m backend.cli send
```

## 5. Tests

```bash
pip install -r requirements-dev.txt
pytest
```
The tests replace Claude and Gmail with fakes, so they need no key and no network.

## 6. Project map

| File | Step | Job |
|---|---|---|
| `backend/extractor.py` | 1 + 3 | text or screenshot -> `JobInfo` (tool use forces structured output) |
| `backend/writer.py` | 2 | `JobInfo` + `profile.md` -> subject, body, resume choice |
| `backend/gmail_client.py` | 4 | build the email with attachment, create draft, send |
| `backend/validator.py` | 5 | placeholder, subject, company, length, resume, email checks |
| `backend/db.py` | 6 | SQLite queue, statuses, atomic `claim`, crash recovery |
| `backend/pipeline.py` | 6 | ingest + the bulk loop with per-item error isolation |
| `backend/sender.py` | 7 | send approved items with delay and daily cap |
| `backend/main.py` | 7 | FastAPI endpoints used by the UI |
| `frontend/src/App.jsx` | 7 | review screen: screenshot next to the email, approve, send |
| `backend/cli.py` | | command-line version |

## 7. Known limits

- One job per screenshot. A screenshot with several jobs is not split.
- Email addresses read from images can contain a misread character. That is why nothing is sent without your review.
- Posts that say "apply on our website only" are skipped (no email to send to).
- Gmail can restrict accounts that send many similar emails quickly. Keep the delay and daily limit.
