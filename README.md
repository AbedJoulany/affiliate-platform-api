# Affiliate Platform API

Product A is a single-operator Affiliate Marketing Assistant MVP with a FastAPI backend and Next.js frontend. It supports AliExpress discovery, deterministic recommendations, AI content, a provider-aware Queue, Telegram, and Facebook Pages. It is not a SaaS marketplace.

## Stack

- Python 3.12
- FastAPI
- PostgreSQL 16
- SQLAlchemy 2.0 (async)
- Alembic
- JWT authentication with short-lived access tokens and rotating opaque refresh tokens
- Pydantic v2
- Docker & Docker Compose
- Next.js 15, TypeScript, TanStack Query, and TailwindCSS

## Documentation

Full project documentation lives in [`docs/`](./docs/):

Start with the [current project status](./docs/PROJECT_STATUS.md). It is the
single current status authority for the verified source baseline, accepted
evidence, confirmed blockers, and next task. The current source revision is
always verified against `main` and `origin/main`; production identity is tracked
separately.

Use the [Server & Operations Guide](./docs/OPERATIONS.md) for routine access,
monitoring, shutdown, recovery, and the current automation boundary. Use the
[Project Audit & Cleanup Plan](./docs/PROJECT_AUDIT.md) for repository findings
and approved cleanup stages. Historical documents are retained under
`docs/archive/` or labeled in place and are not current operational authority.

| Doc | Topic |
| --- | --- |
| [01-project-overview.md](./docs/01-project-overview.md) | Vision, architecture, tech stack |
| [02-Frontend-Architecture.md](./docs/02-Frontend-Architecture.md) | Frontend structure & workspaces |
| [03-design-system.md](./docs/03-design-system.md) | Visual tokens & patterns |
| [04-component-library.md](./docs/04-component-library.md) | Component registry |
| [05-routing-and-navigation.md](./docs/05-routing-and-navigation.md) | Routes & navigation |
| [06-api-integration.md](./docs/06-api-integration.md) | API contracts & integration status |
| [07-development-guidelines.md](./docs/07-development-guidelines.md) | Coding standards |
| [08-implementation-roadmap.md](./docs/08-implementation-roadmap.md) | Feature checklist & roadmap |
| [09-cursor-prompts.md](./docs/09-cursor-prompts.md) | AI development prompts |
| [10-production-readiness.md](./docs/10-production-readiness.md) | Release & security runbook |
| [PROJECT_STATUS.md](./docs/PROJECT_STATUS.md) | Single current status authority |
| [12-current-state-and-automation-roadmap.md](./docs/12-current-state-and-automation-roadmap.md) | Current state and controlled-automation dependencies |
| [product-a-mvp-roadmap.md](./docs/product-a-mvp-roadmap.md) | Canonical Product A roadmap and acceptance gates |

### Evidence and ownership

`PROJECT_STATUS.md` and `OPERATIONS.md` are the only current authorities.
Implementation, CI, controlled validation, previously accepted deployment
evidence, and unverified production observations are kept distinct. Dated
reports and archived/planning documents are historical evidence or proposals.
Routine approved development may proceed on a feature branch; merging, live
provider calls, production access, automation activation, credentials, billing,
and new product scope remain owner-approval gates.

The intended centralized board is **Affiliate Platform — Product A**. During
this phase, GitHub Projects was not available through the operational MCP and
the local GitHub CLI credential was not usable, so the GitHub issue backlog is
the canonical project-management fallback. The board should reuse these issues
when Project access is restored; do not create a parallel task list in the
repository.

## Architecture

```
app/
├── auth/          # Authentication module (User, JWT, login/register/me)
├── api/           # HTTP routes and dependencies
├── core/          # Config, database
├── models/        # SQLAlchemy ORM models
├── repositories/  # Data access layer
├── schemas/       # Pydantic request/response models
└── services/      # Business logic layer
```

## Domain Models

| Entity | Description |
|--------|-------------|
| **User** | Platform users (`admin` or `user`) |
| **Product** | Shared product catalog with pricing, AliExpress `affiliate_url`, and `commission_rate` |
| **TelegramChannel** | Connected Telegram channels with bot permission status |
| **FacebookPage** | Workspace-scoped manually connected Page with encrypted server-side token |
| **QueueItem** | Provider-aware scheduled or published Telegram/Facebook post |
| **QueuePublishAttempt** | Provider-specific attempt history, including failed and ambiguous outcomes |

## Quick Start (Docker)

The root `docker-compose.yml` is development-only: it mounts source code and
runs an implicit migration. Do not use it for production or routine release
updates. For a safer local core stack, use the supervised Compose file and run
migrations only as a separately approved local action:

```bash
cp .env.example .env
docker compose -f docker-compose.supervised.yml up -d --build db redis
docker compose -f docker-compose.supervised.yml up -d --build api frontend
```

API: http://127.0.0.1:8000  
Docs: http://127.0.0.1:8000/docs  
Frontend: http://127.0.0.1:3000

Readiness checks:

```bash
curl --fail --silent http://127.0.0.1:8000/health
curl --fail --silent http://127.0.0.1:8000/ready
```

## Local Development

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

# Start PostgreSQL (or use docker compose up db)
alembic upgrade head
uvicorn app.main:app --reload
```

Windows development does not require Docker Desktop or WSL2. Use the local
Python/Node toolchains for lightweight checks and GitHub Actions for Linux
container validation. Do not use production data or provider credentials in a
development checkout.

## Production UI tunnel on Windows

The approved production UI is accessed through the repository launcher:

```powershell
.\tools\affiliate-platform-tunnel.ps1
```

It preserves SSH host-key verification, binds both forwards to loopback, reuses
an already verified matching tunnel, refuses occupied ports without stopping
unrelated processes, checks the UI and API health endpoints, and then opens:
`http://127.0.0.1:13000/login`. Close only the matching launcher tunnel with:

```powershell
.\tools\affiliate-platform-tunnel.ps1 -Close
```

Create the optional Desktop shortcut named `Affiliate Platform` with:

```powershell
.\tools\affiliate-platform-tunnel.ps1 -InstallShortcut
```

The frontend bundle uses the build-time API URL
`http://127.0.0.1:8000/api/v1`; do not substitute `localhost:13000` for the
approved browser origin.

## Authentication Module

Located at `app/auth/`:

| File | Purpose |
|------|---------|
| `models.py` | SQLAlchemy `User` model |
| `security.py` | bcrypt password hashing, JWT access tokens |
| `repository.py` | User data access (SQLAlchemy 2.0 async) |
| `service.py` | Register and login business logic |
| `dependencies.py` | `get_auth_service`, `get_current_user`, `CurrentUser` |
| `router.py` | `/register`, `/login`, `/me` endpoints |
| `schemas.py` | Pydantic v2 request/response models |

Protected routes inject the current user via FastAPI dependencies:

```python
from app.auth.dependencies import CurrentUser

@router.get("/example")
async def example(current_user: CurrentUser):
    return current_user.email
```

The backend issues short-lived access tokens and rotating opaque refresh tokens. Refresh
tokens are stored as hashes server-side, are single-use, and are never sent as Bearer
tokens. Public registration exists at the API level, but the single-operator MVP does
not provide public onboarding UI.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/register` | Register a new user |
| POST | `/api/v1/auth/login` | Login (OAuth2 form) |
| GET | `/api/v1/auth/me` | Current user profile |
| POST | `/api/v1/auth/refresh` | Rotate an opaque refresh token |
| POST | `/api/v1/auth/logout` | Revoke a refresh token |
| GET | `/api/v1/products` | List products (pagination, title search, status filter) |
| GET | `/api/v1/products/{id}` | Get product by ID |
| POST | `/api/v1/products` | Create product (admin) |
| PATCH | `/api/v1/products/{id}` | Update product (admin) |
| DELETE | `/api/v1/products/{id}` | Delete product (admin) |
| POST | `/api/v1/channels` | Register Telegram channel (auth required) |
| GET | `/api/v1/channels` | List channels with pagination |
| PUT | `/api/v1/channels/{id}` | Update channel |
| DELETE | `/api/v1/channels/{id}` | Delete channel |
| POST | `/api/v1/channels/{id}/refresh-permissions` | Refresh Telegram bot permissions |
| GET/POST | `/api/v1/facebook/pages` | List or connect Facebook Pages |
| POST | `/api/v1/facebook/pages/{id}/validate` | Revalidate a Page token |
| PATCH/DELETE | `/api/v1/facebook/pages/{id}` | Replace, disable, or remove a Page connection |
| POST | `/api/v1/ai-content/generate` | Manual AI Studio generation by `product_id` or `url` |
| POST | `/api/v1/automation/content/preview` | Explicit, paid, stateless generation preview for up to two server-selected products |
| POST | `/api/v1/automation/queue/prepare` | Explicit, cost-confirmed preparation of up to two validated products as scheduled Queue items; `execution_available` remains false |
| GET | `/api/v1/products/recommendations` | Authenticated deterministic recommendations |
| POST | `/api/v1/queues` | Create queue item |
| GET | `/api/v1/queues` | List queue items (filter by status, paginated) |
| GET | `/api/v1/queues/{id}` | Get queue item |
| PATCH | `/api/v1/queues/{id}` | Update queue item |
| POST | `/api/v1/queues/{id}/publish` | Publish queue item to its configured Telegram or Facebook destination |
| GET | `/api/v1/queues/{id}/attempts` | Provider-specific publish-attempt history |
| DELETE | `/api/v1/queues/{id}` | Delete queue item |
| POST | `/api/v1/aliexpress/import` | Import product from AliExpress Affiliate API |

## Environment Variables

See `.env.example` for the baseline configuration options. The Facebook encryption
key is documented below and remains a local/server-only addition because the
pre-existing `.env.example` is intentionally preserved unchanged. Change
`JWT_SECRET_KEY` before deploying to production.

Set `TELEGRAM_BOT_TOKEN` to enable live bot permission checks against the Telegram Bot API. Without it, channels are stored with `bot_permission_status: unknown`.

Facebook Page tokens are entered through the authenticated Pages UI and remain encrypted
server-side. `FACEBOOK_TOKEN_ENCRYPTION_KEY` must be configured for Page credentials;
generate a 32-byte URL-safe Base64 key and keep it outside Git. The key is not recoverable
from the database.

Configure `OPENAI_API_KEY` or `GEMINI_API_KEY` and set `AI_DEFAULT_PROVIDER` (`openai` or `gemini`) for AI content generation.

Set `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, and optionally `ALIEXPRESS_TRACKING_ID` to import products via the official AliExpress Affiliate API.

AliExpress requests use the **official IOP SDK** (`iop.IopClient`, `iop.IopRequest`) against `https://api-sg.aliexpress.com/sync`. The SDK owns signing, timestamps, and HTTP transport — the application does not use `httpx` or manual MD5 signing for AliExpress calls.

## Celery & Scheduled Publishing

Background workers use **Redis** as the Celery broker and automatically publish queue items:

| Task | Schedule | Action |
|------|----------|--------|
| `process_publish_queue` | Every 60s (configurable) | Publishes due **scheduled** posts and ready **queued** posts |
| `refresh_hot_products` | Every 6 hours | Syncs hot AliExpress products into the catalog |
| `refresh_trending_products` | Every 6 hours | Syncs trending AliExpress products into the catalog |
| `refresh_categories` | Every 24 hours | Refreshes cached AliExpress category tree |

### Docker (explicit local layers)

```bash
# Core services only; this does not activate automation.
docker compose -f docker-compose.supervised.yml up -d --build db redis api frontend

# Optional automation processes, only after a separate activation decision.
docker compose -f docker-compose.supervised.yml \
  -f docker-compose.automation.yml --profile automation up -d celery-worker celery-beat
```

The core command starts PostgreSQL, Redis, API, and Frontend. Worker and Beat
are a separate automation layer and must never be started implicitly by routine
infrastructure startup. Starting containers does not authorize publishing.

### Local development

```bash
# Terminal 1 — Redis
docker run -d -p 6379:6379 redis:7-alpine

# Terminal 2 — Worker
celery -A app.worker.celery_app worker --loglevel=info

# Terminal 3 — Beat scheduler
celery -A app.worker.celery_app beat --loglevel=info
```

### Environment

```env
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0
CELERY_PUBLISH_INTERVAL_SECONDS=60
CELERY_PUBLISH_BATCH_SIZE=50
```

### Manual task trigger

```python
from app.worker.tasks.publishing import process_publish_queue, publish_queue_item_task

process_publish_queue.delay()
publish_queue_item_task.delay("queue-item-uuid")
```

## Migrations

```bash
alembic revision --autogenerate -m "description"
alembic upgrade head
```

The main-branch migration head is `027`. Migration `023` adds reservation reviews
and operator audit events; migration `024` changes the product, Queue, and
automation snapshot affiliate URL columns to `TEXT` so long provider URLs are
preserved. Migration `027` adds durable discovery evidence and automation
provenance fields. Phase 9B.5.4, Phase 9C.2, Phase 10, Phase 11 validation, supervised
deployment hardening, and Phase 12.1B/12.1C.2 are merged. The Import First flow
requires explicit import before product-backed AI navigation and never substitutes
`product_url` for a missing affiliate URL. Unattended execution remains disabled.
Historical migrations `001–023` must not be edited; new schema changes require a
later additive migration and verified downgrade path.

## Tests

```bash
pip install -e ".[dev]"
pytest

cd frontend
npm ci
npm run typecheck
npm run lint
npm test
npm run build
npm run test:e2e
```

## AliExpress Product Discovery

Official AliExpress Affiliate/Open Platform APIs only (no scraping). Discovery routes are mounted under `/api/v1/products` **before** the `/{product_id}` CRUD route.

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/products/discover` | Public | General discovery with filters/sort |
| GET | `/products/discover/hot` | Public | Hot selling products |
| GET | `/products/discover/deals` | Public | Featured promo / best deals |
| GET | `/products/discover/trending` | Public | Smart-match trending products |
| GET | `/products/discover/category/{category_id}` | Public | Products by category |
| GET | `/products/search` | Public | Keyword search |
| POST | `/products/search/image` | Public | Image search (DS API; disabled by default) |
| POST | `/products/import-url` | Admin | Import product from AliExpress URL |
| POST | `/products/import` | Admin | Import by URL or product ID |
| POST | `/products/import/batch` | Admin | Batch import by product IDs |

Use `persist=true` on discovery/search endpoints to upsert results into PostgreSQL. Product score uses **40% rating · 30% orders · 20% discount · 10% reviews**.

Configure AliExpress credentials and optional discovery tuning in `.env` (see `.env.example`).

### IOP SDK layout

| Path | Purpose |
|------|---------|
| `iop/` | Official AliExpress Open Platform IOP SDK (vendored) |
| `app/aliexpress/api_client.py` | Async adapter: builds `IopRequest`, executes via SDK, retries/rate-limits |
| `app/aliexpress/client.py` | Affiliate-specific API methods (import, discovery) |
