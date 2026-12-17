# Render Public Staging & Production Deployment Runbook

## 1. Blueprint Infrastructure (`render.yaml`)

This repository includes [render.yaml](../render.yaml) and [Dockerfile](../Dockerfile):

- **Web Service (`job-email-agent`)**: Docker runtime on branch `production-upgrade`, health check `/api/ready`, proxy-aware Uvicorn (`--proxy-headers --forwarded-allow-ips='*'`), persistent disk mounted at `/var/data`.
- **PostgreSQL (`job-email-agent-db`)**: Managed PostgreSQL wired into `DATABASE_URL`.
- **Storage**: Uses `/var/data` by default (`STORAGE_BACKEND=local`), or set `STORAGE_BACKEND=s3` with `S3_BUCKET`, `S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, and `AWS_SECRET_ACCESS_KEY` for S3/R2/Supabase object storage.

## 2. Deploy Staging on Render

1. In Render Dashboard -> **New -> Blueprint**, connect `https://github.com/jadhavS04/job-email-agent` (branch `production-upgrade`).
2. Render creates `job-email-agent-db` and `job-email-agent` and generates `SECRET_KEY`.
3. Fill the secret/environment values in Render **Environment**:
   - `GEMINI_API_KEY`: Your Google AI Studio key.
   - `APP_BASE_URL`: `https://<your-render-service>.onrender.com`
   - `CORS_ORIGINS`: `https://<your-render-service>.onrender.com`
   - `GOOGLE_CLIENT_ID` & `GOOGLE_CLIENT_SECRET`: From Google Cloud Console **Web application** OAuth client.
   - `GOOGLE_OAUTH_REDIRECT_URI`: `https://<your-render-service>.onrender.com/oauth2callback`
   - `TEST_EMAIL_ADDRESS`: Your test recipient inbox.
   - `DRY_RUN`: Keep `"true"` during staging tests.
   - `AUTOPILOT_ENABLED`: Keep `"false"`.
   - `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`: Razorpay **Test Mode** keys.
   - Optional `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` for production password reset emails.
4. Verify `/api/health` and `/api/ready` return HTTP `200` with `"dialect": "postgres"`.

## 3. Google OAuth Staging & Production Setup

1. Google Cloud Console -> **APIs & Services -> Credentials -> Create OAuth client ID -> Web application**.
2. Add Authorized redirect URI: `https://<your-domain>/oauth2callback`.
3. Keep `https://www.googleapis.com/auth/gmail.send` as the only scope.
4. Add staging testers under **OAuth consent screen -> Test users**, or submit for Google OAuth verification (linking `/privacy` and `/terms`) before public launch.

## 4. Razorpay Test Mode Webhook Setup

1. Razorpay Dashboard (**Test Mode**) -> **Webhooks -> Add New Webhook**.
2. URL: `https://<your-domain>/api/billing/razorpay/webhook`.
3. Secret: Copy to `RAZORPAY_WEBHOOK_SECRET` in Render.
4. Subscribe to events: `order.paid`, `payment.captured`, `payment.failed`, `payment.refunded`, `refund.processed`.

## 5. Backups & Rollback Procedure

- **Backups**: Enable Render PostgreSQL automated backups and/or schedule `pg_dump` exports; back up `/var/data` snapshots or enable bucket versioning if using `STORAGE_BACKEND=s3`.
- **Rollback**:
  1. In Render Dashboard -> **Deploys**, select the previous known-good deploy and click **Rollback to this deploy**.
  2. Restore PostgreSQL snapshot if a schema change must be reverted.
  3. Immediately set `DRY_RUN=true` in Render Environment if an email delivery regression is ever suspected.
