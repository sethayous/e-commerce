# PhsarKhmer Smart E-Commerce

A multi-vendor e-commerce platform built as a monorepo:

- **Backend (`app/`)** — FastAPI API for authentication, catalog, cart,
  coupons, orders, payments (Stripe, PayPal, ABA PayWay, vendor QR),
  inventory, logistics, reviews, wishlist, recommendations, analytics,
  notifications, chatbot, vendor, and admin domains. Background work uses
  Celery with RabbitMQ and Redis; periodic jobs run in Celery beat;
  recommendation training runs in a dedicated ML worker; Elasticsearch
  provides optional product search.
- **Frontend (`frontend/`)** — Next.js 16 App Router storefront, vendor
  portal, and admin panel.
- **Infrastructure** — Docker Compose stacks for development and production,
  Caddy reverse proxy, and GitHub Actions CI/CD that publishes images to GHCR.

Canonical agent guidance lives in [`AGENTS.md`](AGENTS.md) (imported by
[`CLAUDE.md`](CLAUDE.md)). Architecture details are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), deployment and temporary
testing in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md), and seed image sources
in [`docs/SEED_IMAGE_CREDITS.md`](docs/SEED_IMAGE_CREDITS.md).

## Tech stack

| Layer | Versions |
| --- | --- |
| Backend | Python 3.13 (`.python-version`), FastAPI 0.139, Pydantic 2.13, SQLAlchemy 2.0 async, Alembic 1.18 |
| Data services | PostgreSQL 16, Redis 7, RabbitMQ 3.13 (Celery 5.5), Elasticsearch 8.13 |
| Frontend | Next.js 16.2 (`output: "standalone"`), React 19, TypeScript 5.9, Tailwind CSS 4, Zustand, TanStack Query, Vitest 4, Node 24 |
| Delivery | Docker Compose, Caddy 2, GitHub Actions, GHCR |

## Quick start (Docker Compose)

Prerequisites: Docker Desktop/Engine with Compose v2.

```powershell
copy .env.example .env
```

Edit `.env` and set at least `SECRET_KEY` (64-character hex recommended),
`POSTGRES_PASSWORD`, and `RABBITMQ_PASSWORD`. Generate a secret with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

List-valued settings must stay single-quoted JSON arrays (Docker Compose
strips the outer quotes before passing them to the container):

```env
BACKEND_CORS_ORIGINS='["http://localhost:3000","http://localhost:8000","http://127.0.0.1:3000","http://127.0.0.1:8000"]'
ALLOWED_HOSTS='["localhost","127.0.0.1","10.0.2.2","host.docker.internal","api","testserver"]'
```

Start the stack:

```powershell
docker compose up -d --build
docker compose ps
```

The API entrypoint waits for PostgreSQL and runs `alembic upgrade head`
automatically. Seed the deterministic demo catalog when you need sample data
(`SEED_DATA=false` by default in `.env.example`):

```powershell
docker compose exec api python scripts/seed_all.py
# Destructive reset of application data (development only)
docker compose exec api python scripts/seed_all.py --reset
```

Services exposed in development:

| Service | URL / port |
| --- | --- |
| Storefront | http://localhost:3000 |
| API | http://localhost:8000 |
| Swagger UI / ReDoc | http://localhost:8000/docs · http://localhost:8000/redoc |
| Health check | http://localhost:8000/health/ready |
| PostgreSQL | `localhost:5432` |
| Redis | `localhost:6379` |
| RabbitMQ / management UI | `localhost:5672` · http://localhost:15672 |
| Elasticsearch | http://localhost:9200 |
| pgAdmin (optional profile) | `docker compose --profile tools up -d` |

Demo accounts created by `seed_all.py`:

| Role | Accounts | Password |
| --- | --- | --- |
| Admin | `admin@example.com` | `AdminPass1` |
| Vendors | `vendor001@example.com` … `vendor010@example.com` | `VendorPass1` |
| Customers | `customer001@example.com` … `customer010@example.com` | `CustomerPass1` |

Useful seed and maintenance commands:

```powershell
# Optional Elasticsearch index initialization / reindex
docker compose exec api python scripts/setup_elasticsearch.py --init --reindex
# Recommendation model training (runs in the ML image)
docker compose exec ml-worker python scripts/train_recommendations.py
# Health check across services
docker compose exec api python scripts/check_health.py
```

## Local development

### Backend (Python 3.13)

`.python-version` pins Python 3.13. `requirements/*.in` are the tracked source
lists (compiled with `pip-compile` using Python 3.13); `requirements/*.txt` are
the generated pinned install files. Update both together when changing
dependencies.

```bash
python -m pip install -r requirements/test.txt
export SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
export POSTGRES_PASSWORD=test-password
export RABBITMQ_PASSWORD=test-password
export ELASTICSEARCH_ENABLED=false
export ENABLE_RATE_LIMITING=false
ruff check app scripts
python scripts/verify_backend.py
pytest --cov=app --cov-report=term-missing
```

Backend tests use in-memory SQLite and do not require external services. They
live under `app/tests/unit` (with an API integration test in
`app/tests/integration`); `pytest.ini` sets `testpaths = app/tests` and
`asyncio_mode = auto`. Run a single file with
`pytest app/tests/unit/test_cart_service.py -v`.

### Frontend (Node 24)

```bash
cd frontend
npm ci
npm run dev
npm run type-check
npm run lint
npm run test
npm run build
npm run check          # type-check + lint + test + build
```

`npm run generate:api` regenerates `frontend/src/types/openapi.d.ts` from a
running API (`OPENAPI_URL`, default `http://localhost:8000/openapi.json`).
Next.js 16 has breaking changes; read `frontend/AGENTS.md` and the bundled
docs under `frontend/node_modules/next/dist/docs/` before frontend work.

## Project layout

```text
app/
  api/            # FastAPI routers per domain, aggregated in app/api/router.py
  core/           # settings, database, security, middleware, redis, health, exceptions
  models/         # SQLAlchemy ORM models grouped by domain
  repositories/   # data-access layer
  services/       # business logic
  schemas/        # Pydantic request/response models
  ml/             # recommendation engine, training pipeline, model serving helpers
  workers/        # Celery app, queues, beat schedule, background tasks
  static/         # uploaded media and seed assets (categories, vendors, products)
  tests/          # pytest suites (SQLite in-memory)
alembic/          # migration environment and revisions
frontend/         # Next.js 16 App Router application
docker/           # Dockerfiles, Caddyfile, API entrypoint
scripts/          # seeding, Elasticsearch setup, recommendation training, verification
docs/             # architecture, deployment, seed image credits
.github/workflows # CI (lint/test/build) and CD (GHCR build/publish + optional SSH deploy)
```

## Configuration notes

- Copy `.env.example` for development and `.env.production.example` for
  production. Never commit `.env`, `.env.local`, `.env.production*`, keys, or
  secrets.
- Payment credentials (`STRIPE_*`, `PAYPAL_*`, `ABA_PAYWAY_*`) are backend-only
  and empty by default. PayPal and ABA PayWay default to sandbox hosts unless
  `PAYPAL_MODE=live` / `ABA_PAYWAY_MODE=live`; the optional `*_BASE_URL` values
  override the host.
- Public frontend variables such as `NEXT_PUBLIC_API_URL` and
  `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` are build-time values for the frontend
  image. Browser calls use `/api/*` and Next.js rewrites them to the API.
- `APP_ENV=production` enforces additional startup guardrails (non-placeholder
  secret, no wildcard CORS/hosts, `DEBUG=false`).

## Deployment and CI/CD

- **CI** (`.github/workflows/ci.yml`) runs `ruff`, `scripts/verify_backend.py`,
  and `pytest` on Python 3.13, plus type-check, lint, test, and build on Node 24.
- **CD** (`.github/workflows/cd.yml`) triggers after a successful CI run on
  `main` (or manually), builds and publishes `api`, `worker`, `beat`,
  `ml-worker`, and `frontend` images to GHCR, and runs the SSH deployment job
  only when server secrets are configured.
- **Production stack** (`docker-compose.prod.yml` + `docker/Caddyfile`) exposes
  only Caddy on ports 80/443, routes `/api/v1/*` directly to the API (canonical
  API/webhook URLs), keeps browser `/api/*` requests on Next.js so the version
  prefix rewrite applies, and keeps data services internal.
- See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for server setup, GitHub
  secrets/variables, rollback, and instructions for temporary live testing
  without a server (local production stack + Cloudflare Quick Tunnel).
