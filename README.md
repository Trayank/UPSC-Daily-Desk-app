# UPSC Daily Desk

Private, invite-only UPSC Daily Current Affairs Aggregator & Study Group Hub built with Django, Neon PostgreSQL, WhiteNoise, Tailwind CSS, and Vercel serverless deployment.

## Features
- **Invite-only access**: All views and API endpoints require authentication; unauthenticated visitors redirect to `/login/`. `/signup/` is disabled unless `GROUP_INVITE_CODE` is set.
- **Official RSS aggregation**: Seeds and fetches official RSS feeds from PIB, RBI, The Hindu, and The Indian Express via `manage.py fetch_feeds` or `POST /api/cron/fetch-feeds/`.
- **IST-aligned digests**: `TIME_ZONE = "Asia/Kolkata"` converts feed timestamps to IST so articles land on the right daily digest date.
- **UPSC GS Auto-Tagger**: Editable keyword mapper in `desk/upsc_tags.py` tags `GS1`–`GS4`, `IR`, `Economy`, `Environment`, `Science & Tech`, and `Prelims`.
- **Collaborative Revision**: Mark Read, Bookmark to Revision Vault (`/bookmarks/`), edit GS tags, add Prelims/Mains/Doubt Group Notes, and share manual links (`/add/`).

## Local Setup

1. **Create a virtual environment and install dependencies**:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configure environment variables**:
   ```bash
   cp .env.example .env
   ```
   Leave `DATABASE_URL` empty to use local SQLite (`db.sqlite3`), or set your Neon PostgreSQL connection string (`?sslmode=require`).

3. **Run migrations, create an admin user, and seed official feeds**:
   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py seed_feeds
   python manage.py fetch_feeds
   ```

4. **Start the local server**:
   ```bash
   python manage.py runserver
   ```

## Neon + Vercel Deployment

1. **Neon PostgreSQL**: Create a Neon project and copy the **pooled** connection string (`?sslmode=require`). Django configures `CONN_MAX_AGE=0` automatically for serverless safety.
2. **Vercel**:
   - Import the repository in Vercel (`vercel.json` routes traffic to `api/index.py`).
   - Add Environment Variables in Vercel:
     - `SECRET_KEY`
     - `DEBUG=False`
     - `ALLOWED_HOSTS=.vercel.app,yourdomain.com`
     - `CSRF_TRUSTED_ORIGINS=https://your-app.vercel.app`
     - `DATABASE_URL` (Neon pooled URL)
     - `GROUP_INVITE_CODE` (optional; leave blank to create users only in Django Admin)
     - `CRON_SECRET` (random bearer token for feed fetching)
   - Run `python manage.py migrate`, `python manage.py createsuperuser`, and `python manage.py seed_feeds` once against `DATABASE_URL`.
3. **Scheduled Feed Fetching (GitHub Actions)**:
   - Set repository secrets `APP_URL` (e.g. `https://your-app.vercel.app`) and `CRON_SECRET`.
   - `.github/workflows/fetch_feeds.yml` runs at `06:30 IST` and `20:00 IST` daily and also supports manual dispatch.
