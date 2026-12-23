# AGENTS.md

Canonical guide for AI agents working in this repository. Read this before
changing code, configuration, tests, or CI/CD. If you only need the condensed
version, `CLAUDE.md` imports this file.

> `README.md`, `docs/ARCHITECTURE.md`, and `docs/DEPLOYMENT.md` are maintained
> in sync with the code. If documentation and code disagree, treat the actual
> code/config as the source of truth and update the docs.

## Project overview

PhsarKhmer Smart E-Commerce is a monorepo:

- **Backend (`app/`)**: FastAPI API for authentication, catalog, cart, orders,
  coupons, payments (Stripe, PayPal, ABA PayWay, vendor QR), inventory,
  logistics, reviews, wishlist, recommendations, analytics, notifications,
  chatbot, vendor, and admin domains. Background work runs on Celery/RabbitMQ;
  periodic jobs run in Celery beat; recommendation training uses a dedicated ML
  worker/image; Redis provides cache/rate-limit/results and Elasticsearch
  provides product search.
- **Frontend (`frontend/`)**: Next.js 16 App Router storefront/vendor/admin UI.
- **Infrastructure (`docker/`, `docker-compose*.yml`, `.github/workflows/`)**:
  Dockerfiles, dev/prod Compose stacks, Caddy reverse proxy, CI and CD.
- **Scripts (`scripts/`)**: deterministic demo seeding, Elasticsearch setup,
  recommendation training, backend verification, health checks, and remote
  production deployment.
- **Migrations (`alembic/`)**: Alembic environment and schema revisions.

Backend request flow: `app/api/<domain>/router.py` → `app/services/` →
`app/repositories/` → SQLAlchemy models in `app/models/<domain>/`. Pydantic
request/response models live in `app/schemas/`; action-specific contracts that
do not map 1:1 to ORM tables live in `app/api/contracts.py`.

## Required agent workflow

Follow this sequence for every bug fix, feature, or behavioral change:

1. **Study the request and current implementation.** Read the relevant
   routers, services, repositories, models, schemas, frontend callers, tests,
   and docs before editing. Verify the actual behavior in the repository and
   resolve ambiguity from the code rather than guessing.
2. **Implement the change.** Keep the diff scoped, follow the layered
   architecture and existing patterns, and update schemas, migrations,
   frontend types/clients, env templates, and docs together when a contract
   changes.
3. **Test thoroughly.** Add or update automated tests for happy paths, edge
   cases, and regressions. Run targeted tests while iterating, then all required
   checks: backend `ruff check app scripts`, `python scripts/verify_backend.py`,
   and full `pytest` with coverage; frontend `npm run check` (type-check, lint,
   test, build). Test Alembic migrations against PostgreSQL when the schema
   changes, validate both Compose configs when infrastructure changes, and run
   an end-to-end check for cross-layer flows when practical.
4. **Optimize where practical.** Review query/index efficiency, unnecessary
   serialization or network round trips, React re-renders, bundle/build impact,
   and avoid over-engineering. Keep improvements covered by tests.
5. **Test security.** Review authentication/authorization, input validation,
   injection risks, secrets exposure, CORS/CSRF/cookie/origin behavior, rate
   limits, webhook verification, upload validation, and production guardrails.
   Add negative/security tests for sensitive changes. Never log or commit
   credentials or tokens.
6. **Open a PR and merge through CI/CD.** Sync with `origin/main`, create a
   feature branch, commit only scoped changes, push the branch, and open a pull
   request. Wait for the required CI checks `Backend (Python 3.13)` and
   `Frontend (Node 24)` to pass. The active `main` ruleset requires a PR with 0
   approving reviews and has no bypass actors, so agents may merge their own PR
   after both checks pass using the GitHub API. Never push directly to `main`,
   force-push, or bypass rules/checks. After merge, confirm the CD workflow
   triggered by the successful CI run on `main` builds/publishes the images
   (and deploys when SSH secrets are configured).
7. **Align `README.md` after the change.** Whenever setup, configuration,
   running, testing, or demo behavior changes, update/rewrite `README.md` so it
   accurately explains how to set up, run, and demo the project. Verify commands
   and credentials against the actual repository before committing; docs-only
   updates follow the same branch → PR → CI → merge workflow.

### Canonical versions

Use these (from `.python-version`, requirements, and CI/Dockerfiles):

- Python 3.13 in `.python-version`, CI, and Docker; requirements are compiled
  with Python 3.13. FastAPI 0.139, Pydantic 2.13 / pydantic-settings 2.11,
  SQLAlchemy 2.0 async (asyncpg runtime, psycopg sync for Alembic),
  Alembic 1.18.5.
- PostgreSQL 16, Redis 7, RabbitMQ 3.13 with Celery 5.5, Elasticsearch 8.13.
- Next.js 16.2 (App Router, `output: "standalone"`), React 19, TypeScript 5.9,
  Tailwind CSS 4, Zustand, TanStack Query, Vitest 4 + jsdom, ESLint 9.
- CI and the frontend image use Node 24; newer local Node versions (for example
  Node 26) also work because `frontend/src/__tests__/setup.ts` explicitly binds
  jsdom's `localStorage`/`sessionStorage`.
- Production images and deployment use GHCR, Docker Compose, and Caddy 2.

## Important files

| Path | Purpose |
| --- | --- |
| `app/core/config/settings.py` | All backend settings, env validation, derived URLs, production guardrails |
| `app/core/health.py` | `/health/live` (liveness) and `/health/ready` (readiness; requires PostgreSQL only) |
| `app/main.py` | App factory, lifespan/startup checks, middleware, static mount, routers, health routes |
| `app/workers/tasks.py` | Celery app, task queues (`default,emails,payments,ml`), beat schedule |
| `app/core/database/types.py` | `JSONType` = `JSON().with_variant(JSONB(), "postgresql")` for SQLite-compatible tests |
| `app/tests/conftest.py` | Test environment defaults (no external services required) |
| `pytest.ini` | `testpaths = app/tests`, `asyncio_mode = auto` |
| `.python-version` | Pins Python 3.13 for local tooling |
| `requirements/*.in` / `requirements/*.txt` | Tracked dependency source lists and pip-compile outputs (compiled with Python 3.13) |
| `scripts/verify_backend.py` | Verifies ORM mappings, unique OpenAPI operation IDs, and no heavyweight ML imports in the API |
| `alembic/env.py` | Uses `settings.SYNC_DATABASE_URL` and `Base.metadata` |
| `docs/ARCHITECTURE.md` | Current architecture, data model, frontend, ML, and delivery guide |
| `frontend/next.config.ts` | Standalone output and `/api/*`, `/static/*` rewrites |
| `frontend/src/lib/api/client.ts` | Shared browser/server HTTP client; memory-only access token, HttpOnly cookie refresh, retry-on-401 |
| `frontend/AGENTS.md` | Mandatory Next.js 16 agent rule: read relevant docs in `frontend/node_modules/next/dist/docs/` before frontend changes |
| `.github/workflows/ci.yml` | CI jobs and triggers |
| `.github/workflows/cd.yml` | GHCR build/publish and SSH deployment workflow |
| `docker-compose.yml` | Local development stack |
| `docker-compose.prod.yml` | Production stack with GHCR images and Caddy |
| `docker/Caddyfile` | Production routing (keeps `/api/*` on Next.js) |
| `.env.example` / `.env.production.example` | Tracked environment templates |
| `scripts/deploy_remote.sh` | Server-side pull, start, health checks, rollback |
| `docs/DEPLOYMENT.md` | Server setup, GitHub secrets/variables, deploy/rollback, troubleshooting |

## Local development

Prerequisites: Docker Desktop/Engine with Compose v2 (and Node 24 only if
running frontend commands outside Docker).

```powershell
copy .env.example .env
# edit .env: set a 64-char SECRET_KEY and POSTGRES_PASSWORD (and other passwords)
docker compose up -d --build
```

`.env` list values must be single-quoted JSON arrays, exactly as in
`.env.example`:

```env
BACKEND_CORS_ORIGINS='["http://localhost:3000","http://localhost:8000","http://127.0.0.1:3000","http://127.0.0.1:8000"]'
ALLOWED_HOSTS='["localhost","127.0.0.1","10.0.2.2","host.docker.internal","api","testserver"]'
```

pydantic-settings JSON-decodes complex fields before validators run; Docker
Compose strips the outer single quotes and passes valid JSON to the container.
Unquoted CSV values in `.env` cause a `SettingsError` at startup (CSV works only
when passed directly as an environment variable through Compose interpolation).

Dev stack services: API `http://localhost:8000` (docs `/docs`, health
`/health/ready`), frontend `http://localhost:3000`, PostgreSQL 5432, Redis
6379, RabbitMQ 5672 / UI 15672, Elasticsearch 9200, plus `worker`, `beat`, and
`ml-worker`. Optional `pgadmin` runs with `docker compose --profile tools up -d`.

The API entrypoint waits for PostgreSQL, runs `alembic upgrade head` when
`RUN_MIGRATIONS=true` (default true), and only runs `scripts/seed_all.py` when
`APP_ENV=development` and `SEED_DATA=true`. Seeding also works explicitly:

```powershell
# Idempotent demo data: 1 admin, 10 vendors, 10 customers, catalog, coupons, activity
docker compose exec api python scripts/seed_all.py
# Destructive reset of application data; development only
docker compose exec api python scripts/seed_all.py --reset
# Recommendation model training (needs the ML image)
docker compose exec ml-worker python scripts/train_recommendations.py
# Optional Elasticsearch index init / reindex
docker compose exec api python scripts/setup_elasticsearch.py --init --reindex
```

Demo credentials are printed by `seed_all.py` (admin is `admin@example.com` /
`AdminPass1`).

## Commands

### Backend (Python 3.13)

CI installs `requirements/test.txt` (includes base, dev, and ML deps) and runs
with these env vars:

```bash
export SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
export POSTGRES_PASSWORD=test-password
export RABBITMQ_PASSWORD=test-password
export ELASTICSEARCH_ENABLED=false
export ENABLE_RATE_LIMITING=false

python -m pip install -r requirements/test.txt
ruff check app scripts
python scripts/verify_backend.py
pytest --cov=app --cov-report=term-missing
```

`pytest` uses in-memory SQLite and does not need Docker, PostgreSQL, Redis,
RabbitMQ, Elasticsearch, or Stripe. Run a single file with
`pytest app/tests/unit/test_cart_service.py -v`. `requirements/*.in` are the
tracked source lists and `requirements/*.txt` are the pinned/compiled install
files generated with Python 3.13 (`pip-compile --no-strip-extras`); update both
consistently when changing dependencies (pin inputs in `.in` and regenerate all
affected `.txt` files).

Alembic (run inside the API container so env and DB wiring are correct):

```bash
docker compose exec api alembic current
docker compose exec api alembic upgrade head
docker compose exec api alembic revision --autogenerate -m "describe change"
```

The dev Compose API bind-mounts `app/`, `alembic/`, `scripts/`, and
`alembic.ini`, so generated migrations appear in the working tree.

### Frontend (Node 24 in CI/Docker)

```bash
cd frontend
npm ci                 # use npm ci, not npm install
npm run dev
npm run type-check
npm run lint
npm run test
npm run test:watch
npm run build
npm run check          # type-check + lint + test + build
```

Before editing frontend code, follow `frontend/AGENTS.md`: this is Next.js 16
with breaking changes from older versions; read the relevant guide under
`frontend/node_modules/next/dist/docs/` first.

`npm run generate:api` regenerates `frontend/src/types/openapi.d.ts` from
`OPENAPI_URL` (default `http://localhost:8000/openapi.json`); run it with the
API up and review the diff when backend schemas change.

## Testing conventions

- **Backend tests**: SQLite in-memory via `aiosqlite`; no external services.
  Required env defaults are set at import time in `app/tests/conftest.py`.
  Because `get_settings()` is `lru_cache`d and `settings` is instantiated at
  import, set test env vars before importing app modules. Patch/mock external
  clients (Redis, RabbitMQ, Stripe, SMTP, etc.) in tests.
- **Portable ORM types**: use `app.core.database.types.JSONType`
  (`JSON().with_variant(JSONB(), "postgresql")`) rather than raw `JSONB` for
  JSON columns so SQLite `create_all()` works; avoid PostgreSQL-only types or
  operators in ORM models used by unit tests.
- **Cart/order tests**: `CartItem` and `Order` flows are variant-based
  (`ProductVariant` + `Inventory` per variant); seed products with a variant
  and variant inventory as the existing tests do.
- **API contracts**: keep request/response models in `app/schemas/` or
  `app/api/contracts.py`, and keep route paths/OpenAPI operation IDs unique and
  consistent with tests such as `app/tests/unit/test_application.py`.
  `scripts/verify_backend.py` fails if the API imports heavyweight ML modules
  (`numpy`, `pandas`, `scipy`, `sklearn`), so keep those behind ML services or
  worker tasks.
- **Frontend tests**: Vitest with jsdom; setup
  (`frontend/src/__tests__/setup.ts`) mocks `next/navigation`, `next/image`,
  and `react-hot-toast`, binds jsdom storage for Node 26+, and provides
  jest-dom matchers. Tests live in `frontend/src/__tests__/`.

## CI/CD and runtime routing

CI triggers on push/PR to `main`, `laptop`, `desktop`, and manual
`workflow_dispatch`. The two CI jobs are `Backend (Python 3.13)` and
`Frontend (Node 24)`; both are required status checks in the active `main`
ruleset. The ruleset targets the default branch, requires a pull request (0
approving reviews), allows merge/squash/rebase, blocks deletion and
non-fast-forward pushes, and has no bypass actors. Agents must open a PR and
merge only after both checks pass; never push directly to `main`, force-push,
or bypass the ruleset.

CD triggers via `workflow_run` after a successful CI run on a `main` push, or
manually (`workflow_dispatch` with optional `ref`). Manual runs verify the
latest `ci.yml` run for the resolved SHA succeeded (`actions: read`). It builds
and pushes `api`, `worker`, `beat`, `ml-worker`, and `frontend` (production
target) to GHCR with SHA tags, plus `latest` on `main`. Deploy runs only when
`DEPLOY_HOST`, `DEPLOY_USER`, and `DEPLOY_SSH_KEY` secrets exist; otherwise it
is skipped after publishing images. Full setup and rollback steps are in
`docs/DEPLOYMENT.md`.

Key routing/contract rules for production:

- Browser frontend calls use `NEXT_PUBLIC_API_URL=/api`; server components use
  runtime `API_URL=http://api:8000/api/v1`.
- `frontend/next.config.ts` rewrites `/api/:path*` →
  `${API_URL}/:path*` and `/static/:path*` → API origin `/static/:path*`.
- Caddy routes `/health`, `/health/*`, `/docs`, `/docs/*`, `/redoc`,
  `/openapi.json`, `/static/*`, and `/api/v1`, `/api/v1/*` directly to
  `api:8000`. Browser calls to other `/api/*` paths go to `frontend:3000` so
  the Next.js rewrite (`/api/:path*` → `${API_URL}/:path*`) adds `/api/v1`.
  Keep canonical API/webhook URLs at `/api/v1/...` and browser calls at
  `/api/...`; never route `/api/*` directly to the API without preserving the
  version prefix.
- Payment secret keys stay backend-only in the server `.env`. Public
  `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` and `NEXT_PUBLIC_PAYPAL_CLIENT_ID` are
  Docker build args supplied from GitHub repository variables; changing them
  requires rebuilding the frontend image.
- Production Compose forces internal hostnames (`postgres`, `redis`,
  `rabbitmq`, `elasticsearch`) and runs migrations on API start. Data services
  are not exposed on host ports; only Caddy publishes 80/443.

## Common change checklists

- **New/changed API endpoint**: update schema/router/service/repository, add
  backend tests, run `ruff`, `scripts/verify_backend.py`, and `pytest`; update
  frontend types (`npm run generate:api`) and client code if the response shape
  changes.
- **Model/schema change**: update SQLAlchemy model, create an Alembic migration
  (autogenerate inside `api`), keep SQLite test compatibility (use `JSONType`),
  and add/adjust tests.
- **New backend setting**: add to `app/core/config/settings.py`, `.env.example`,
  `.env.production.example` if production-relevant, wire into
  `docker-compose.yml` and/or `docker-compose.prod.yml`, and add CI env if
  tests/imports need it. List-valued settings must remain single-quoted JSON
  arrays in env files.
- **New public frontend env var**: add Dockerfile `ARG`/`ENV` in
  `docker/Dockerfile.frontend`, CD build args, and document the GitHub variable.
- **Docker/service change**: verify `docker compose config` for dev and
  `docker compose --env-file .env.production.example -f docker-compose.prod.yml
  config` (with a temp copy containing valid passwords), and build the affected
  image(s).
- **Setup/demo/command change**: update `README.md` (and `AGENTS.md` if the
  workflow or verification commands changed) so setup, run, test, and demo
  instructions stay reproducible end to end.

## Guardrails

- Never commit `.env`, `.env.local`, `.env.production*` (templates
  `.env.example` / `.env.production.example` are tracked), private keys, or
  credentials. Do not commit unrelated local artifacts such as generated upload
  images under `app/static/vendor-qr/` or the ignored `.github/modernize/`
  directory.
- Never run destructive production commands or point tests/seeding at
  production data (`seed_all.py --reset`, `docker compose down -v`,
  `alembic downgrade`, volume deletion). Live deployment requires user-provided
  server access/secrets.
- Never push directly to `main`, rewrite shared history, force-push, or merge a
  PR with failing/pending required checks. Use a feature branch, PR, and the
  CI/CD pipeline; delete merged branches when finished.
- Keep `scripts/*.sh` and Dockerfiles LF; `.gitattributes` enforces this. Watch
  for CRLF when editing on Windows.
- Use `npm ci` in frontend checks/CI to honor `package-lock.json`.
- Keep the API free of heavyweight ML imports; heavy libraries belong in the
  ML image (`requirements/ml.txt`, `docker/Dockerfile.ml`).
- Maintain the existing layered pattern (router → service → repository); avoid
  putting business logic or raw queries in routers.
- Do not commit generated build artifacts, caches, or local database files.
