# Architecture

## Current local MVP

Browser dashboard → FastAPI → local private uploads + SQLite → per-screenshot processing task → Anthropic vision extraction → profile-grounded email draft → dashboard status.

## Processing rules

- Each screenshot is a distinct job record.
- SHA-256 prevents identical file uploads from being processed twice.
- The model must return blank values for fields not legible in the image; recipient email is never guessed.
- Website-only applications are marked SKIPPED.
- AI output is treated as untrusted data and must be validated before any future delivery integration.
- The current implementation does not send email.

## Production target

Next.js/PWA → FastAPI API → authentication and entitlement middleware → PostgreSQL + private object storage → Redis/Celery queue → extraction/matching/writing/validation services → Gmail delivery gate → audit log.

The delivery gate must check user ownership, active subscription, one-time authorization policy, validated recipient, duplicate job fingerprint, daily/monthly quota, attachment selection, dry-run state and account pause status. Delivery should be idempotent and logged. Do not use model output as authorization.
