# PhsarKhmer Smart E-Commerce

A multi-vendor e-commerce platform built as a monorepo:

- **Backend (`app/`)** — FastAPI API for authentication, catalog, cart,
  coupons, orders, payments (Stripe, PayPal, ABA PayWay, vendor KHQR), inventory,
  logistics, reviews, wishlist, recommendations, analytics, notifications,
  chatbot, vendor, and admin domains. Background work uses Celery with RabbitMQ
  and Redis; periodic jobs run in Celery beat; recommendation training runs in a
  dedicated ML worker; Elasticsearch provides optional product search.
- **Frontend (`frontend/`)** — Next.js 16 App Router storefront, customer
  dashboard, vendor portal, and admin panel.
- **Infrastructure** — Docker Compose stacks for development and production,
  Caddy reverse proxy, and GitHub Actions CI/CD that publishes images to GHCR.

Canonical agent guidance lives in [`AGENTS.md`](AGENTS.md) (imported by
[`CLAUDE.md`](CLAUDE.md)). Architecture details are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), deployment and temporary live
testing in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md), and seed image sources in
[`docs/SEED_IMAGE_CREDITS.md`](docs/SEED_IMAGE_CREDITS.md).

## Tech stack

| Layer | Versions |
| --- | --- |
| Backend | Python 3.13 (`.python-version`), FastAPI 0.139, Pydantic 2.13, SQLAlchemy 2.0 async, Alembic 1.18 |
| Data services | PostgreSQL 16, Redis 7, RabbitMQ 3.13 (Celery 5.5), Elasticsearch 8.13 |
| Frontend | Next.js 16.2 (`output: "standalone"`), React 19, TypeScript 5.9, Tailwind CSS 4, Zustand, TanStack Query, Vitest 4, Node 24 |
| Delivery | Docker Compose, Caddy 2, GitHub Actions, GHCR |

## Quick start (Docker Compose)

Prerequisites: Docker Desktop/Engine with Compose v2. Node 24 and Python 3.13
are only needed for running checks outside Docker.

1. Create the local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Edit `.env` and set at least `SECRET_KEY` (32+ characters; 64-character hex
   recommended), `POSTGRES_PASSWORD`, and `RABBITMQ_PASSWORD`. Also replace
   `PGADMIN_DEFAULT_PASSWORD` if you plan to use pgAdmin. Generate a secret:

   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   List-valued settings must stay single-quoted JSON arrays in `.env` (Docker
   Compose strips the outer quotes before passing them to the container):

   ```env
   BACKEND_CORS_ORIGINS='["http://localhost:3000","http://localhost:8000","http://127.0.0.1:3000","http://127.0.0.1:8000"]'
   ALLOWED_HOSTS='["localhost","127.0.0.1","10.0.2.2","host.docker.internal","api","testserver"]'
   ```

3. Start the development stack:

   ```powershell
   docker compose up -d --build
   docker compose ps
   ```

   The API entrypoint waits for PostgreSQL and runs `alembic upgrade head`
   automatically (`RUN_MIGRATIONS=true`). Development seeding only runs during
   startup when `APP_ENV=development` and `SEED_DATA=true`; the default
   `.env.example` sets `SEED_DATA=false`, so seed explicitly when needed.

4. Seed the deterministic demo dataset:

   ```powershell
   docker compose exec api python scripts/seed_all.py
   # Clean baseline: wipes application data but preserves migrations (development only)
   docker compose exec api python scripts/seed_all.py --reset
   ```

   Seeding is idempotent. It creates 1 admin, 10 vendors, 10 customers, 8
   categories, 100 products (10 per vendor) with 700 variants and per-variant
   inventory, 5 coupons, wishlist items, reviews, and recommendation behavior
   events. Store KHQR images and saved cards are intentionally left empty. Set
   `SEED_DOWNLOAD_IMAGES=false` to skip remote photo attempts; failures fall back
   to generated local SVG artwork, so seeding never depends on an image host.

Development services:

| Service | URL / port |
| --- | --- |
| Storefront | http://localhost:3000 |
| API | http://localhost:8000 |
| Swagger UI / ReDoc | http://localhost:8000/docs · http://localhost:8000/redoc |
| Health (`/health/live`, `/health/ready`) | http://localhost:8000/health/ready |
| PostgreSQL | `localhost:5432` |
| Redis | `localhost:6379` |
| RabbitMQ / management UI | `localhost:5672` · http://localhost:15672 |
| Elasticsearch | http://localhost:9200 |
| pgAdmin (optional profile) | `docker compose --profile tools up -d` → http://localhost:5050 |

## Demo data and accounts

Accounts created by `scripts/seed_all.py`:

| Role | Accounts | Password |
| --- | --- | --- |
| Admin | `admin@example.com` | `AdminPass1` |
| Vendors | `vendor001@example.com` … `vendor010@example.com` | `VendorPass1` |
| Customers | `customer001@example.com` … `customer010@example.com` | `CustomerPass1` |

Seeded deals shown on `/deals` and usable at checkout:

| Code | Offer | Minimum order |
| --- | --- | --- |
| `WELCOME10` | 10% off (once per customer) | $25 |
| `SAVE20` | $20 off | $100 |
| `KHMER15` | 15% off | $40 |
| `WEEKEND5` | $5 off | $30 |
| `FLASH30` | 30% off | $60 |

## Demo walkthrough

Run `docker compose up -d --build` and seed the data first, then open
http://localhost:3000.

### 1. Storefront and customer flow

1. Browse the home page, **Products**, and **Deals** (`/deals`) for sale items
   and copyable coupons. Open a store page (`/stores/<username>`) or a product
   page to see images, variants, ratings, and approved reviews.
2. Sign in at `/auth/login` with `customer001@example.com` / `CustomerPass1`.
   The customer account already has seeded addresses and wishlist items.
3. Select a variant and quantity, add to cart, and optionally toggle wishlist
   from product cards or detail pages.
4. Open checkout, choose a saved address, apply a coupon such as `WELCOME10`,
   and select a payment method:
   - **Cash on Delivery** works without external credentials and creates plus
     registers the payment immediately.
   - **Stripe card** requires `STRIPE_SECRET_KEY` and
     `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` (plus webhook configuration for
     verified completion).
   - **PayPal Card** requires `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET`, and
     `NEXT_PUBLIC_PAYPAL_CLIENT_ID`.
   - **KHQR / ABA PayWay** requires the vendor's uploaded KHQR image (vendor
     **Store** tab); the customer scans each store's QR, submits the payment,
     and the vendor confirms receipt. `ABA_PAYWAY_*` settings cover the direct
     PayWay gateway.
5. After checkout, use `/dashboard` for profile and password, saved addresses,
   orders and order detail, wishlist, and payment methods. Paid orders record
   recommendation behavior and server-side analytics purchase events once the
   payment is confirmed (online payment, vendor KHQR confirmation, or COD
   delivery); checkout pages do not submit client-side `purchase` events.

### 2. Vendor portal flow

Sign in with `vendor001@example.com` / `VendorPass1` (redirects to `/vendor`):

- **Overview** — revenue KPIs, charts, and an exportable 30-day CSV report.
- **Orders** — latest order fulfillments; advance status through
  `confirmed → processing → shipped → delivered` and confirm vendor KHQR
  payments.
- **Products** — create and edit products, variants, and inventory.
- **Store** — update the store avatar and upload the ABA KHQR image used by
  KHQR checkout.

### 3. Admin panel flow

Sign in with `admin@example.com` / `AdminPass1` (redirects to `/admin`):

- **Overview** — platform KPIs, top stores by 30-day revenue, and recommendation
  engine status/metrics.
- **Vendors / Customers** — search accounts and activate/deactivate them.
- **Deals & Coupons** — review, create, and update coupons.
- **+ Create Vendor** — provision a new vendor account.
- **Store Reports** — expandable per-store daily revenue and top products.

### 4. API docs and optional services

- OpenAPI docs: http://localhost:8000/docs and http://localhost:8000/redoc.
- Health: `/health/live` (liveness), `/health/ready` (readiness, PostgreSQL),
  and `/health`.

```powershell
# Optional Elasticsearch index initialization and product reindexing
docker compose exec api python scripts/setup_elasticsearch.py --init --reindex
# Optional recommendation model training (runs in the ML worker image)
docker compose exec ml-worker python scripts/train_recommendations.py
# Check service health from inside the API container
docker compose exec api python scripts/check_health.py
```

## Local development and tests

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

On PowerShell, replace each `export KEY=value` with `$env:KEY="value"`.

Backend tests use in-memory SQLite and do not need Docker, PostgreSQL, Redis,
RabbitMQ, Elasticsearch, or Stripe. They live under `app/tests/unit` (with API
integration tests in `app/tests/integration`); `pytest.ini` sets
`testpaths = app/tests` and `asyncio_mode = auto`. Run one file with
`pytest app/tests/unit/test_cart_service.py -v`.

Alembic migrations run inside the API container where environment and database
wiring are correct:

```powershell
docker compose exec api alembic current
docker compose exec api alembic upgrade head
docker compose exec api alembic revision --autogenerate -m "describe change"
```

### Frontend (Node 24)

Docker Compose already runs the frontend dev server. For host-side commands:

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

To run `npm run dev` on the host against the Compose API, copy
`frontend/.env.local.example` to `frontend/.env.local` and use
`API_URL=http://localhost:8000/api/v1` and
`NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1` (`api` only resolves inside
Compose). `npm run generate:api` regenerates `frontend/src/types/openapi.d.ts`
from a running API (`OPENAPI_URL`, default
`http://localhost:8000/openapi.json`). Next.js 16 has breaking changes; read
`frontend/AGENTS.md` and the bundled docs under
`frontend/node_modules/next/dist/docs/` before frontend work.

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
- Authentication uses short-lived memory-only access tokens and rotating
  `HttpOnly` refresh cookies scoped to `/api` (`REFRESH_COOKIE_*`; `Secure` is
  forced in staging/production). Browser requests must come from an origin in
  `BACKEND_CORS_ORIGINS`, and the host must be listed in `ALLOWED_HOSTS`. Use
  the same hostname (`localhost` or `127.0.0.1`) consistently in the browser.
- Rate limiting keys on the resolved client IP and sends `Retry-After` and
  `X-RateLimit-*` headers on limited responses. `X-Forwarded-For` is ignored
  unless the direct peer is listed in `TRUSTED_PROXIES` (single-quoted JSON
  array of IPs/CIDRs); the forwarding chain is resolved right-to-left so
  client-supplied prefixes cannot spoof the address. Leave `TRUSTED_PROXIES`
  empty when clients connect directly to the API. Stripe and ABA PayWay webhook
  endpoints are exempt from rate limiting.
- Failed-login throttling is enabled by default (`LOGIN_THROTTLE_ENABLED=true`)
  and tracks failures in Redis by normalized email hash
  (`LOGIN_MAX_FAILED_ATTEMPTS=5`) and resolved client IP
  (`LOGIN_IP_MAX_FAILED_ATTEMPTS=20`) within
  `LOGIN_FAILED_WINDOW_SECONDS=900`. Throttled logins return `429` with
  `Retry-After` and `Cache-Control: no-store`; bad credentials always return the
  generic `Invalid email or password` error and unknown emails still run a dummy
  password verification. The check fails open with a warning if Redis is
  unavailable. Successful login clears only the email counter so the IP-wide
  guessing budget remains windowed.
- Password changes require the current password and a new 8–128 character
  password with an uppercase letter and a digit that differs from the current
  one. Changing the password revokes every refresh token for the account, clears
  the refresh cookie with `Max-Age=0`, and marks the response `no-store`; the
  profile page signs the user out to authenticate again. Access tokens carry
  the user's `token_version` (`ver` claim); changing a password, deactivating an
  account, changing a role, logging out, logging out of all devices, or
  revoking a session bumps that version and invalidates previously issued access
  tokens.
- Sensitive write routes enforce Redis-backed per-actor/IP limits when
  `ENABLE_RATE_LIMITING=true` and fail open if Redis is unavailable: analytics
  ingestion (per user/IP/session), chatbot create/read/message endpoints (per
  capability-token hash, user, or IP), and review submit/update/delete/helpful/
  moderation routes.
- Review titles are limited to 255 characters and bodies to 5000 characters,
  and unknown fields are rejected. Editing a review returns it to pending
  moderation while preserving verified-purchase status. Helpful votes are
  deduplicated per user in `review_helpful_votes` and the endpoint is
  idempotent.
- Analytics accepts only bounded strict event payloads (client `purchase`
  events are rejected, product IDs must exist, metadata is size/depth bounded,
  and session IDs are validated). Purchase events are recorded server-side once
  per order item when an order becomes paid (`purchase:<order_id>:<item_id>`
  dedupe key).
- Chatbot conversations bound message count (200), message length (4000
  characters), initial messages (50), and metadata size/depth. Signed-in
  conversations are owned by `user_id`; guest conversations receive a random
  `X-Chatbot-Token` capability token whose SHA-256 hash is stored server-side.
  Clients may append only `user` messages, and cross-owner reads/writes are
  rejected.
- Stale unpaid orders (`pending` or `confirmed`, older than
  `UNPAID_ORDER_EXPIRY_MINUTES`, default 60) are cancelled by the Celery beat
  task `expire-stale-unpaid-orders` every
  `UNPAID_ORDER_EXPIRY_INTERVAL_MINUTES` (default 15), in batches of
  `UNPAID_ORDER_EXPIRY_BATCH_SIZE` (default 100) while
  `UNPAID_ORDER_EXPIRY_ENABLED=true`. Expiry reuses the guarded cancel flow,
  restoring reserved/consumed stock and coupon usage once, failing pending
  payments, and skipping paid, fulfilled, processing, or shipped orders.
- Product, store avatar, and ABA KHQR uploads accept JPEG, PNG, or WebP files up
  to 5 MB after validating both the declared content type and file magic bytes.
  Upload rows commit explicitly before replaced vendor avatar/KHQR files are
  removed, and newly written files are cleaned up if the database write or
  commit fails.
- Next.js serves a static Content Security Policy and baseline browser headers
  (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`) and
  hides `X-Powered-By`. The CSP restricts defaults to self while allowing the
  Stripe, PayPal, and ABA PayWay origins used by checkout (development adds
  `'unsafe-eval'` and websockets). Production Caddy adds HSTS and matching
  global headers while leaving the Next.js CSP intact.
- Unexpected `500` responses return a generic error envelope and never include
  tracebacks unless `EXPOSE_TRACEBACKS=true` in `APP_ENV=development` or
  `APP_ENV=test`. `DEBUG` does not expose response tracebacks, and startup
  rejects `EXPOSE_TRACEBACKS=true` in staging/production. Stack traces remain in
  server logs.
- Checkout pricing is always recomputed server-side from current active
  variants and inventory; client-supplied prices and totals are rejected by the
  strict request schema. Stock is atomically reserved, consumed, and restored,
  and coupon usage limits (global and per-customer) are enforced transactionally
  with redemption records. Cancelling or fully refunding an order releases its
  coupon redemption and restores consumed inventory exactly once.
- Checkout accepts an optional idempotency key (`Idempotency-Key` header or
  `idempotency_key` body; a mismatch is rejected) stored on the order with a
  unique `(user_id, idempotency_key)` index. Retries replay the existing order
  instead of creating duplicates, and the storefront keeps a per-checkout key
  across retries until checkout succeeds.
- Orders and fulfillments advance through a one-way state machine (`pending` to
  `confirmed`, `processing`, `shipped`, `delivered`, plus terminal `cancelled`
  and `refunded`). Customers can cancel only unfulfilled unpaid orders, vendors
  can advance and confirm payments only for their own fulfillments, and admin
  status changes follow the same transitions. Customer order, payment, shipment,
  address, and saved-payment-method endpoints are scoped to the owning account;
  vendor product and order endpoints reject cross-vendor access.
- Payment initialization and completion lock the order and payment, reject
  terminal orders and refunded payments, validate provider-reported amounts and
  currencies against the order, and use deterministic provider idempotency keys
  per attempt. Refunds are admin-only, use a strict payload (optional amount,
  3-letter currency, and idempotency key), cannot exceed the refundable balance,
  and validate the provider result before updating payment, order, and
  fulfillment state; full refunds restore inventory and coupons, while partial
  refunds keep the order active.
- Stripe and ABA PayWay webhook deliveries are deduplicated persistently in
  `payment_webhook_events` (Stripe event ID, with a payload-hash fallback, or
  ABA `tran_id`, plus a status suffix for non-success callbacks) after signature
  verification. Replayed deliveries return `200` with `"duplicate": true`; the
  claim commits atomically with payment updates so failed processing rolls back
  the claim and provider retries work. Callbacks for terminal orders or refunded
  payments are claimed and ignored, and failure callbacks never downgrade
  succeeded or refunded payments.
- Payment credentials (`STRIPE_*`, `PAYPAL_*`, `ABA_PAYWAY_*`) are backend-only
  and empty by default. PayPal and ABA PayWay default to sandbox hosts unless
  `PAYPAL_MODE=live` / `ABA_PAYWAY_MODE=live`; the optional `*_BASE_URL` values
  override the host.
- Public frontend variables such as `NEXT_PUBLIC_API_URL`,
  `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY`, and `NEXT_PUBLIC_PAYPAL_CLIENT_ID` are
  build-time values for the frontend image. Browser calls use `/api/*` in
  production and Next.js rewrites them to the API.
- `APP_ENV=production` enforces startup guardrails: non-placeholder `SECRET_KEY`,
  no wildcard CORS/hosts, and `DEBUG=false`. `/docs` and `/openapi.json` are
  disabled in production unless `DOCS_ENABLED=true`.

## Deployment and CI/CD

- **CI** (`.github/workflows/ci.yml`) runs on pushes/PRs and manual dispatch. The
  required checks are `Backend (Python 3.13)` (`ruff`,
  `scripts/verify_backend.py`, `pytest`) and `Frontend (Node 24)` (`npm ci`,
  type-check, lint, test, build).
- The active `main` ruleset requires a pull request with 0 approving reviews,
  both required checks passing, and blocks direct pushes, force pushes, and
  branch deletion. Follow the workflow in [`AGENTS.md`](AGENTS.md): feature
  branch → PR → CI → merge.
- **CD** (`.github/workflows/cd.yml`) triggers after a successful CI run on
  `main` (or manually), builds and publishes `api`, `worker`, `beat`,
  `ml-worker`, and `frontend` images to GHCR with SHA tags (plus `latest` on
  `main`), and runs the SSH deployment job only when server secrets are
  configured.
- **Production stack** (`docker-compose.prod.yml` + `docker/Caddyfile`) exposes
  only Caddy on ports 80/443, routes `/api/v1/*` and canonical webhook URLs
  directly to the API, keeps browser `/api/*` requests on Next.js so the
  version-prefix rewrite applies, and keeps data services internal.
- See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for server setup, GitHub
  secrets/variables, rollback, and instructions for temporary live testing
  without a server (local production stack + Cloudflare Quick Tunnel).
