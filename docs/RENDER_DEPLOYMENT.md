# Apliora (Agentic Data Labs) — Free / Low-Cost Production Stack

- **Frontend (`https://apliora.agenticdatalabs.in`)**: Cloudflare Pages (₹0, global CDN, auto-HTTPS)
- **Backend (`apliora-api`)**: Render Free Web Service (Docker, `render.yaml`, `plan: free`, `healthCheckPath: /api/ready`)
- **Database (`PostgreSQL`)**: Neon (`neon.tech`) or Supabase free managed PostgreSQL (`DATABASE_URL`)
- **File Storage (`Resumes & Screenshots`)**: Cloudflare R2 (`STORAGE_BACKEND=s3`, 10 GB free)

---

## 1. Create Free Database (Neon PostgreSQL)
1. Sign in to https://neon.tech with GitHub and create a project `apliora`.
2. Copy the PostgreSQL connection string (`postgresql://...?sslmode=require`) for `DATABASE_URL`.

## 2. Create Free File Storage (Cloudflare R2)
1. In **Cloudflare Dashboard → R2 Object Storage**, create bucket `apliora-storage`.
2. Create an R2 API token with **Object Read & Write** for `apliora-storage`.
3. Note:
   - `S3_BUCKET=apliora-storage`
   - `S3_ENDPOINT_URL=https://<YOUR_CLOUDFLARE_ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `S3_REGION=auto`
   - `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`

## 3. Deploy Free Backend on Render (`render.yaml`)
1. Sign in to https://dashboard.render.com with GitHub → **New + → Blueprint**.
2. Select `jadhavS04/job-email-agent`, branch `production-upgrade`.
3. Render creates `apliora-api` on `plan: free` and generates `SECRET_KEY`.
4. Fill in the secret env vars (`DATABASE_URL`, `S3_*`, `AWS_*`, `GEMINI_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI=https://<your-render-app>.onrender.com/oauth2callback`, `TEST_EMAIL_ADDRESS`, `RAZORPAY_*`).
5. Keep `DRY_RUN=true` and `AUTOPILOT_ENABLED=false` during staging.
6. Verify `https://<your-render-app>.onrender.com/api/ready` returns HTTP `200` with `"database": "ok"` and `"dialect": "postgres"`.

## 4. Deploy Free Frontend on Cloudflare Pages
1. In **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**.
2. Select `jadhavS04/job-email-agent`, branch `production-upgrade`:
   - **Root directory**: `frontend`
   - **Build command**: `npm ci && npm run build`
   - **Build output directory**: `dist`
   - **Environment variable**: `VITE_API_BASE_URL=https://<your-render-app>.onrender.com`
3. In the Pages project → **Custom domains**, add `apliora.agenticdatalabs.in` (Cloudflare configures DNS + HTTPS automatically without disturbing existing `agenticdatalabs.in` records).

## 5. Google OAuth & Razorpay Test Mode Webhooks
- **Google Cloud Console**: Create a **Web application** OAuth client with Authorized redirect URI `https://<your-render-app>.onrender.com/oauth2callback`, scope `https://www.googleapis.com/auth/gmail.send`, and link `https://apliora.agenticdatalabs.in` + `/privacy` + `/terms`.
- **Razorpay Test Mode**: Register webhook `https://<your-render-app>.onrender.com/api/billing/razorpay/webhook` with `RAZORPAY_WEBHOOK_SECRET` for `order.paid`, `payment.captured`, `payment.failed`, `payment.refunded`, and `refund.processed`.

## 6. Backups & Rollback
- Use Neon/Supabase point-in-time snapshots or `pg_dump` backups, plus R2 bucket lifecycle/versioning.
- Roll back via Render **Deploys → Rollback to this deploy**, and set `DRY_RUN=true` immediately if any delivery issue occurs.
