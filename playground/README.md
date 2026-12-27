# causal-lift hosted app (playground)

A real product, not a demo.  Magic-link auth, persistent experiments, the full
geo / SKU holdout design + analysis workflow in a polished UI.  The OSS
library underneath does all the math.

## Local development

```bash
# 1. From the repo root, install the library in editable mode
pip install -e .

# 2. Install playground backend deps
pip install -r playground/backend/requirements.txt

# 3. Start the API (from the repo root so imports resolve)
python -m uvicorn playground.backend.main:app --reload --port 8000

# 4. In another terminal, start the React frontend
cd playground/frontend && npm install && npm run dev

# 5. Open http://localhost:5173 and sign up with any email.
#    The magic link prints to the uvicorn console (dev mode).
```

### Tests

```bash
pip install pytest
python -m pytest playground/tests
```

CI does not run these; it installs only the library.

## Deploy to Fly.io

```bash
# 1. Install the Fly CLI: https://fly.io/docs/flyctl/install/
fly auth login

# 2. From the repo root, set up the app + 1 GB persistent volume
fly apps create causal-lift     # or whatever name you want
fly volumes create cl_data --size 1 --region iad

# 3. Configure secrets (so magic links actually email)
fly secrets set \
    RESEND_API_KEY="re_your_key_here" \
    FROM_EMAIL="auth@your-domain.com" \
    APP_URL="https://causal-lift.fly.dev" \
    ALLOWED_ORIGINS="https://causal-lift.fly.dev"

# 4. Deploy
fly deploy --config playground/fly.toml

# 5. Open it
fly apps open
```

**Cost: ~$5/month** for a single shared-cpu-1x machine with 512 MB RAM and a
1 GB persistent volume.  Scales to ~100 active brand managers before you'd
need to upgrade.

### Sending real emails

In production you need an SMTP provider.  The cheapest credible option is
[Resend](https://resend.com) — 100 emails/day free, then $20/month for 50k
emails.  Sign up, verify your sending domain, set the API key as a Fly secret.

Until you do, magic-link URLs print to the Fly log (`fly logs`) — usable for
your own testing but obviously not for real users.

## What's where

| Surface | Purpose |
|---|---|
| `backend/main.py` | FastAPI app: auth, CRUD on experiments, holdout design + analyze, MMM |
| `backend/db.py` | SQLite schema + helpers for users, sessions, experiments |
| `backend/auth.py` | Magic-link issue + verify, Resend email integration |
| `frontend/src/pages/` | Login, Dashboard, NewHoldout wizard, ExperimentView |
| `frontend/src/api.ts` | Typed client for every endpoint above |
| `Dockerfile` | Multi-stage build: Vite → static, FastAPI serves static + API |
| `fly.toml` | Fly.io deployment config (1 machine, 1 volume, HTTPS) |

## What's intentionally NOT in v1

- Stripe billing
- Multi-user team workspaces
- Slack / Discord webhook integrations
- PDF / email report delivery
- Direct retail-media-network API integrations (Amazon Ads, Walmart Connect)
- A `/landing` marketing page (this build assumes users arrive from a
  LinkedIn DM that explains the value prop)

These all ship in v2+ once the wedge is validated with paying customers.

## Architecture decision: why SQLite?

SQLite on a Fly persistent volume is enough for the first 50–500 active users.
Postgres would be needed if (a) we hit multi-region scale, (b) team
workspaces require row-level security, or (c) we want a dashboard ORM with
migrations.  Until then, one file, zero ops.

When the time comes to migrate: SQLite → Postgres via `pgloader`, swap the
connection string in `db.py`, done in an afternoon.
