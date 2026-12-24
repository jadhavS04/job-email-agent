# Delivery Status — Apliora AI (v2.1.0)

## Production Stack
- **Frontend (`https://apliora.agenticdatalabs.in`)**: React 18 + Vite deployed on Cloudflare Pages (`frontend/dist`)
- **Backend (`https://apliora-api.onrender.com`)**: FastAPI deployed on Render (`render.yaml`, `/api/ready`)
- **Database**: Neon PostgreSQL (`DATABASE_URL`) with SQLite fallback for local development
- **Private Storage**: Cloudflare R2 S3-compatible bucket (`STORAGE_BACKEND=s3`) for user PDF resumes and job screenshots
- **Auth, Email & Billing**: Per-user sessions, Fernet-encrypted Gmail OAuth (`gmail.send`), Pro batch review queue, account-bound 5-screenshot promo rewards, and Razorpay checkout/verify/webhook/reconcile

## Remaining External Setup Before Public Launch
1. **Cloudflare R2 verification**: Confirm `S3_BUCKET`, `S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` in Render and verify upload/preview of a resume + screenshot.
2. **SMTP password reset**: Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` in Render.
3. **Google OAuth verification**: Verify `agenticdatalabs.in` in Google Search Console, publish app in Google Auth Platform, and complete `gmail.send` verification.
4. **Razorpay live switch**: Test Test-Mode checkout + webhook, then complete KYC and switch to Live keys.
5. **Final safety switch**: Set `DRY_RUN=false` in Render only after staging verification passes (`AUTOPILOT_ENABLED=false` remains permanently disabled).
