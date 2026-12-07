# Lex & Marx Case Desk: Backend (FastAPI + PostgreSQL)

REST API for the React frontend in `../lex-marx-frontend`.

## Stack
FastAPI, SQLAlchemy 2, PostgreSQL, Alembic migrations, JWT (python-jose), bcrypt password hashing (passlib).

## Setup
```bash
# 1. PostgreSQL: create a user and database
psql -U postgres -c "CREATE USER lexmarx WITH PASSWORD 'lexmarx_dev';"
psql -U postgres -c "CREATE DATABASE lexmarx_case_desk OWNER lexmarx;"

# 2. Python environment
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.lock

# 3. Configuration
cp .env.example .env            # edit DATABASE_URL and set SECRET_KEY + ENCRYPTION_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 4. Tables (migrations) and sample data
alembic upgrade head
python -m app.seed              # use --reset to wipe and re-seed

# 5. Run (behind a trusted proxy, set FORWARDED_ALLOW_IPS in .env)
uvicorn app.main:app --reload --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
```
Interactive API docs: http://localhost:8000/docs

## Seed logins (change these passwords)
| Role | Email | Password |
|---|---|---|
| Admin | admin@lexandmarx.in | ChangeMe@123 (from `SEED_ADMIN_PASSWORD`) |
| Advocate | priya@lexandmarx.in | Advocate@123 |
| Junior | karthik@lexandmarx.in | Junior@1234 |
| Clerk (inactive) | selvi@lexandmarx.in | Clerk@12345 |
| Client (demo 1) | devi@client.lexandmarx.in | Client@1234 |
| Client (demo 2) | praveen@client.lexandmarx.in | Client@1234 |

## Structure
```
app/
  main.py            app, CORS, error handlers
  core/              config (env), security (JWT, hashing), permissions (roles)
  db/                engine/session, declarative base
  models/            SQLAlchemy tables (one file per module)
  schemas/           Pydantic request/response models (camelCase JSON)
  api/               deps (auth), pagination, router, routes/ (one file per module)
  services/          case history, next-hearing sync, dashboard statistics
  seed.py            sample data
alembic/             migrations (0001 = full schema, 0002 = client portal & invites)
tests/               pytest suite (runs against a separate PostgreSQL test database)
```

## Modules and endpoints (all under `/api`)
Auth `/auth/login|logout|me|change-password|invite/{token}|accept-invite` · Users `/users`, `/roles/permissions` · Dashboard `/dashboard` · Cases `/cases` (+ `/import`, `/options`, `/{id}/history|notes|parties`) · Clients `/clients` (+ `/{id}/invite`) · Tasks `/tasks` · Hearings `/hearings` (+ `/reminders`) · Notices `/notices` · High Court watch `/watch` · Monitoring `/monitoring` · Intelligence `/intelligence/judges|court-stats|cause-list` · Connections `/connections` · Documents `/documents` (upload, download, delete).

List endpoints support `page`, `page_size` (max 1000), search (`q`) and module filters. Cases: `court`, `status`, `hearing` (upcoming/review/none), `sort` (recent/hearing/caseNo), `client_id`.

## Roles
Admin: everything. Advocate: manage cases, clients, tasks, hearings, notices, documents, watch; delete tasks, hearings, documents. Junior: same without deletes. Clerk: read everything; manage tasks, hearings, notices, documents. Client: read-only access to their own linked cases, hearings, documents and notices (another client's data returns 404; internal notes and tasks are hidden). Rules live in `app/core/permissions.py`.

## Business rules
- Dashboard numbers are SQL counts, never hardcoded. Upcoming = not disposed and next hearing today or later. Needs date review = not disposed and no date or a past date.
- Hearings and `cases.next_hearing` stay in step: adding, editing or deleting a hearing recomputes the case's next date; typing a date on a case creates the matching hearing.
- Every case change writes a row to case history. Documents are stored under `UPLOAD_DIR` with random file names; type and size are checked.
- Logout revokes the token on the server.

## Tests
```bash
createdb -U postgres lexmarx_test   # owner lexmarx
pytest -q
```

## Connector credentials
Configure in **Connections → Settings** (secrets are encrypted with `ENCRYPTION_KEY`):
- **eCourts services / Madras High Court website**: `apiUrl` (`https://webapi.ecourtsindia.com`), `apiKey` (`eci_live_...`).
- **Email notifications (SMTP)**: `host`, `port`, `username`, `password`, `fromEmail`, `useTls`.
- **WhatsApp reminders**: `phoneNumberId`, `businessAccountId`, `accessToken` (Meta Cloud API).
- **SMS alerts**: `provider` (`twilio` or `msg91`), `accountSid`, `authToken`, `fromNumber`.
- **Google Calendar**: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` in `.env`, then **Connect with Google** OAuth2.
- **Cloud storage**: `provider` (`S3` / `GCS`), `bucket`, `accessKeyId`, `secretAccessKey`. Migrate local uploads with `python -m scripts.migrate_uploads`.

## Not included yet
- Court monitoring and connections store statuses and history only. They do not scrape eCourts or High Court sites, send WhatsApp/SMS/email, or sync calendars. "Run checks" records a manual check cycle.
- No password-reset email flow or refresh tokens (the access token lasts `ACCESS_TOKEN_EXPIRE_MINUTES`). Login rate limiting is in-memory per process.
- Deploy behind HTTPS and set `CORS_ORIGINS` to the real frontend URL.
