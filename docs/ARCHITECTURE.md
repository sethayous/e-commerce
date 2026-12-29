# PhsarKhmer Smart E-Commerce — Architecture Guide

This document describes the current implementation. For agent conventions and
exact commands, see [`AGENTS.md`](../AGENTS.md); for production deployment and
temporary live testing, see [`docs/DEPLOYMENT.md`](DEPLOYMENT.md).

## 1. System overview

```mermaid
flowchart LR
    Browser[Browser / API client] -->|HTTP / HTTPS| Caddy[Caddy reverse proxy<br/>production]
    Browser -->|dev ports 3000 / 8000| Frontend
    Browser -->|dev port 3000| Frontend[Next.js 16 frontend]
    Browser -->|dev port 8000| API[FastAPI API]
    Caddy -->|/* non-API routes| Frontend
    Caddy -->|/api/v1/*, /static/*, /docs, /health/*| API
    Frontend -->|server-side API_URL or /api rewrite| API
    API --> Postgres[(PostgreSQL 16)]
    API --> Redis[(Redis 7)]
    API --> RabbitMQ[(RabbitMQ)]
    API --> ES[(Elasticsearch, optional)]
    API -->|static uploads / seed assets| LocalFS[Local / static files]
    RabbitMQ --> Worker[Celery worker]
    Worker --> Postgres
    Worker --> Redis
    Worker --> RabbitMQ
    Beat[Celery beat] --> RabbitMQ
    Beat --> Worker
    RabbitMQ --> MLWorker[ML worker image]
    MLWorker --> Postgres
    MLWorker --> Redis
    MLWorker --> Artifacts[(ML artifact volume)]
    API --> Artifacts
```

Key versions are pinned in `requirements/*.txt`, `docker/Dockerfile.*`,
`frontend/package.json`, and `.python-version`:

- Python 3.13, FastAPI 0.139, Pydantic 2.13 / pydantic-settings 2.11,
  SQLAlchemy 2.0 async with `asyncpg` at runtime and `psycopg` for Alembic.
- PostgreSQL 16, Redis 7, RabbitMQ 3.13 with Celery 5.5, Elasticsearch 8.13
  (can be disabled with `ELASTICSEARCH_ENABLED=false`).
- Next.js 16.2 App Router (`output: "standalone"`), React 19, TypeScript 5.9,
  Tailwind CSS 4, Zustand, TanStack Query, Vitest 4 + jsdom.
- Node 24 in CI and Docker; Caddy 2 and GHCR for production delivery.

## 2. Backend architecture

Backend request flow:

```text
app/main.py (app factory, middleware, health, static mount)
  -> app/api/router.py (aggregates routers, prefix /api/v1)
    -> app/api/<domain>/router.py
      -> app/services/
        -> app/repositories/
          -> app/models/<domain>/ (SQLAlchemy ORM)
```

- `app/core/` contains configuration (`config/settings.py`), async database
  sessions (`database/session.py`), Redis client, JWT/password security,
  FastAPI auth dependencies (`security/dependencies.py`), Redis-backed rate
  limiting, security headers, logging, and exception handlers.
- `app/schemas/` holds Pydantic request/response models; action-specific
  contracts that do not map 1:1 to ORM tables live in `app/api/contracts.py`.
- `app/api/` domains: `auth`, `users`, `categories`, `products`, `reviews`,
  `wishlist`, `inventory`, `cart`, `coupons`, `orders`, `payments`,
  `logistics`, `notifications`, `recommendations`, `analytics`, `chatbot`,
  `vendor`, and `admin`. All routes are exposed under `/api/v1`.
- `app/services/` implements business logic (for example auth, cart, orders,
  inventory, payments, coupons, product/variant management, reviews, wishlist,
  recommendations, search, notifications, shipments, analytics, chatbot,
  vendor/admin reporting). Routers stay thin and call services.
- `app/models/` groups ORM models by domain: `auth`, `catalog`, `cart`,
  `inventory`, `marketing`, `orders`, `payments`, `shipping`, `notifications`,
  and `analytics`, plus enums and timestamp mixins. JSON columns use
  `app/core/database/types.py::JSONType` so SQLite tests work alongside
  PostgreSQL JSONB.

### Request handling and security

- `create_app()` configures CORS (`BACKEND_CORS_ORIGINS`), trusted hosts
  (`ALLOWED_HOSTS`), GZip, security headers, optional rate limiting
  (`ENABLE_RATE_LIMITING`), request IDs (`X-Request-ID` /
  `X-Response-Time`), centralized exception handlers, `/static` mounting, and
  the versioned API router. `/health/live` is a liveness probe; `/health/ready`
  reports readiness (requires PostgreSQL) and `/health` returns service status.
- Rate limiting (`app/core/middleware/rate_limit.py`) stores sliding windows in
  Redis keyed by resolved client IP and path, fails open when Redis is
  unavailable, returns `Retry-After` and `X-RateLimit-*` headers, and exempts
  payment webhook endpoints. Client IP resolution
  (`app/core/security/client_ip.py`) ignores `X-Forwarded-For` unless the
  direct peer is in `TRUSTED_PROXIES` (validated IP/CIDR list); trusted chains
  are walked right-to-left so spoofed prefixes cannot change the address. The
  same resolver records the IP address on login/refresh token sessions and keys
  failed-login throttling.
- Failed-login throttling (`app/core/security/login_throttle.py`) keeps
  windowed counters in Redis for a SHA-256 normalized-email key
  (`LOGIN_MAX_FAILED_ATTEMPTS`) and client-IP key
  (`LOGIN_IP_MAX_FAILED_ATTEMPTS`) using an atomic Lua increment script.
  Attempts are rejected with `429`, `Retry-After`, and `Cache-Control: no-store`
  before password verification; failures return the generic
  `Invalid email or password` error while unknown emails still perform a dummy
  password verification. Redis errors fail open with a warning. Successful
  login clears the email counter but leaves the IP counter windowed.
- Authentication uses short-lived JWT access tokens kept only in browser
  memory and rotating refresh tokens delivered in an `HttpOnly`, `SameSite`
  cookie scoped to `/api` (`Secure` is forced in staging/production). Refresh
  tokens are persisted server-side (`refresh_tokens`) with a `family_id`:
  rotation issues a new token in the same family, and replaying a revoked or
  rotated token revokes the entire family. Access tokens embed the user's
  `token_version` (`ver`) and `get_current_user` rejects missing, malformed, or
  stale versions; password changes, deactivation, role changes, logout,
  logout-all, session revocation, and refresh-token reuse bump it. Login, refresh,
  and logout validate browser `Origin`/`Referer`/Fetch Metadata against the
  configured frontend and CORS origins. Changing a password enforces the shared
  password policy (`app/core/security/password_policy.py`), rejects reuse of the
  current password, revokes all refresh tokens for the account, and clears the
  refresh cookie with a `Cache-Control: no-store` response. Role-based
  dependencies (`CurrentUser`, `AdminUser`, `VendorUser`, `CustomerUser`,
  `SuperAdminUser`) live in `app/core/security/dependencies.py`; sessions can be
  listed and revoked.
- `app/core/security/route_rate_limit.py` provides Redis-backed per-route
  rate limits with the same fail-open behavior. Analytics ingestion limits by
  user, resolved client IP, and session; chatbot routes limit by user, hashed
  guest capability token, and client IP; review submission, update, delete,
  helpful-vote, and moderation routes are also limited. Strict Pydantic schemas
  reject unknown fields and bound metadata (keys, depth, string length, total
  bytes), chatbot messages, and review content.
- Image uploads use `app/core/security/uploads.py` to enforce JPEG/PNG/WebP
  content types, a 5 MB limit, non-empty content, and matching magic bytes.
  Uploads are written with safe, collision-resistant filenames and commit before
  replaced vendor avatar/KHQR files are removed; failed writes or commits clean
  up the new file with path-guarded deletion that only touches managed static
  upload directories.
- `app/core/config/settings.py` validates environment variables and derived
  URLs. In production it rejects placeholder secrets, wildcard CORS/hosts,
  `DEBUG=true`, and `EXPOSE_TRACEBACKS=true` (also rejected in staging). The
  unhandled-exception handler logs full tracebacks server-side and only returns
  a traceback in the 500 envelope when `EXPOSE_TRACEBACKS=true` in
  `development`/`test`. `/docs`, `/redoc`, and `/openapi.json` are disabled in
  production unless `DOCS_ENABLED=true`.
- `scripts/verify_backend.py` checks ORM mapper configuration, unique OpenAPI
  operation IDs, and that API modules do not import heavyweight ML libraries.

### Data model and migrations

Alembic revisions (starting at `b4d13e471d9c`) create and evolve the schema in
PostgreSQL:

- Users (including `token_version`), roles, addresses, refresh tokens (with
  rotation families), saved payment methods, push devices.
- Categories, products, product images, product variants, inventory per
  variant, inventory transactions, reviews, per-user helpful votes
  (`review_helpful_votes`, unique on `(review_id, user_id)`), wishlist items.
- Carts and cart items, coupons, coupon redemptions (`coupon_redemptions`,
  unique per coupon/order for per-customer limits), orders (including per-user
  `idempotency_key`, unique on `(user_id, idempotency_key)`), order items,
  per-vendor order fulfillments, payments, payment webhook idempotency events
  (`payment_webhook_events`, unique on `(provider, event_id)`), shipments.
- Analytics behavior events (with nullable unique `dedupe_key` for idempotent
  server-side purchase events) and chatbot conversations (unique `session_id`,
  nullable `user_id` owner, and SHA-256 `guest_token_hash` for guest capability
  tokens).

Runtime uses `settings.ASYNC_DATABASE_URL` (`postgresql+asyncpg://...`);
Alembic uses `settings.SYNC_DATABASE_URL` (`postgresql+psycopg://...`) in
`alembic/env.py`.

## 3. Background processing, search, and recommendations

- `app/workers/tasks.py` defines the Celery app (`broker` on RabbitMQ, results
  in Redis). Task queues are `default`, `emails`, `payments`, and `ml`.
  Beat schedules nightly recommendation training (02:00 UTC), hourly low-stock
  checks, daily expired-cart cleanup (03:00 UTC), and stale unpaid-order expiry
  every `UNPAID_ORDER_EXPIRY_INTERVAL_MINUTES` (default 15 minutes).
- Tasks include sending order/welcome emails, sending order-status push
  notifications through FCM (when configured), inventory checks, cart cleanup,
  stale unpaid-order expiry, idempotent purchase analytics backfill
  (`track_purchase_event`), and ML training. Payment webhooks are verified and
  handled by the API payment service; the Celery payment task is a reserved
  hook. Stale-order expiry reuses `OrderService.cancel_order` per order in a
  savepoint, restoring stock and coupon usage once while skipping paid,
  fulfilled, or shipped orders and isolating per-order failures.
- `app/ml/` contains the hybrid recommendation engine, preprocessing, training,
  evaluation, and artifact storage. Heavy dependencies (`numpy`, `pandas`,
  `scipy`, `scikit-learn`) live only in `requirements/ml.txt` and
  `docker/Dockerfile.ml`. The API reads the trained artifact bundle from
  `ML_ARTIFACT_PATH` (default `/app/data/ml/recommendation_bundle.json.gz`),
  shared through the `ml_artifacts` volume. `scripts/train_recommendations.py`
  or the `ml` task can train and publish a bundle.
- Redis provides caching, rate limiting, and Celery result storage.
  Elasticsearch product search is optional (`ELASTICSEARCH_ENABLED`), with
  index initialization/reindexing in `scripts/setup_elasticsearch.py`.
- Payments support Stripe, PayPal, ABA PayWay, and vendor QR flows. Provider
  settings are backend-only; PayPal and ABA PayWay default to sandbox hosts
  based on `PAYPAL_MODE` / `ABA_PAYWAY_MODE` with optional base URL overrides.
  Stripe is imported lazily so the rest of the API and ML image stay light.
  Stripe and ABA PayWay webhook deliveries are signature-verified first, then
  claimed in `payment_webhook_events` inside the request transaction (Stripe
  event ID with payload-hash fallback; ABA `tran_id`, with a status suffix for
  non-success callbacks). Duplicate claims return a safe `200` replay response
  with `"duplicate": true`, while processing failures roll back the claim so
  provider retries can be handled normally.
- Checkout recomputes subtotal, discounts, tax, and shipping from current
  variants and locks the cart, coupon, and inventory during reservation.
  `CheckoutRequest` is strict (unknown fields are rejected), coupon redemptions
  are recorded per order/customer, and cancelling or fully refunding an order
  restores inventory and coupon usage once. Requests can supply an idempotency
  key via the `Idempotency-Key` header or body; a unique per-user index makes
  retries replay the original order.
- Orders and fulfillments follow a one-way state machine; cancel is limited to
  unpaid unfulfilled orders, paid orders must be refunded, and vendor/admin
  transitions are guarded. Payment initialization and completion lock the
  order then payment, reject terminal orders and refunded payments, validate
  provider amounts/currencies, and send per-attempt provider idempotency keys
  with fresh gateway data. Admin-only refunds validate amounts, currency, and
  provider results; partial refunds keep the order active, full refunds mark
  payments/orders/fulfillments refunded and restore inventory and coupon usage.
  Webhooks ignore terminal orders and refunded payments and never downgrade
  paid state from failure events.

## 4. Frontend architecture

- Next.js 16 App Router lives in `frontend/src/app/` with route groups/pages for
  the storefront (`(main)`, `products`, `deals`, `stores`), authentication
  (`auth`), checkout, customer dashboard (`dashboard`), vendor portal
  (`vendor`), and admin panel (`admin`).
- Client state uses Zustand stores (`store/auth-store.ts`, `store/cart-store.ts`)
  and TanStack Query for server state; forms use React Hook Form + Zod.
  Shared icons come from `lucide-react`, charts from Recharts, and toasts from
  `react-hot-toast`. Styling is Tailwind CSS 4 with CSS variables/themes.
- `frontend/src/lib/api/client.ts` is the shared browser/server HTTP client. It
  keeps the access token in memory only, refreshes it from the `HttpOnly`
  refresh cookie with `credentials: "include"` (single-flight plus cross-tab
  `navigator.locks` serialization), retries non-auth requests once after a
  `401`, and purges legacy `localStorage` tokens. Browser calls use
  `NEXT_PUBLIC_API_URL=/api`; server components use runtime
  `API_URL=http://api:8000/api/v1`.
- `frontend/next.config.ts` enables standalone output, disables the
  `X-Powered-By` header, serves security headers from
  `frontend/src/lib/security-headers.ts` (static CSP allowing self plus the
  checkout/payment origins for Stripe, PayPal, and ABA PayWay, `nosniff`,
  `DENY` framing, strict referrer policy, and a restrictive permissions
  policy), and rewrites `/api/:path*` to `${API_URL}/:path*` and
  `/static/:path*` to the backend origin's `/static/:path*`. Allowed remote
  image hosts include localhost, Amazon S3, and Unsplash. Payment SDK script,
  frame, connect, and form-action origins are explicitly allowlisted because
  the CSP avoids per-request nonces to keep App Router pages static.
- Checkout generates a per-checkout idempotency key with
  `frontend/src/lib/checkout-idempotency.ts`, sends it in the checkout request,
  and retains it across failed/retried submissions until checkout succeeds so
  network retries replay the same order.
- Chatbot widget requests include the stored guest capability token
  (`X-Chatbot-Token`) and rotate to a fresh conversation (with a fresh guest
  token) when a session cannot be accessed by the current guest or signed-in
  account. Checkout and payment-result pages no longer send client-side
  `purchase` analytics events; the browser client's event type excludes
  `purchase`, and purchases are recorded server-side when payment confirms.
- OpenAPI types in `frontend/src/types/openapi.d.ts` are regenerated with
  `npm run generate:api` against a running API.
- Frontend tests use Vitest + jsdom (`frontend/src/__tests__/`); layout mocks
  and storage bindings live in `frontend/src/__tests__/setup.ts`.

## 5. Infrastructure and delivery

- **Development (`docker-compose.yml`)** runs `api` (with bind mounts and
  `uvicorn --reload`), `frontend`, PostgreSQL 16, Redis 7, RabbitMQ 3.13,
  Elasticsearch 8.13, `worker`, `beat`, and `ml-worker`, exposing dev ports on
  localhost. The API entrypoint waits for PostgreSQL, runs migrations when
  `RUN_MIGRATIONS=true`, and seeds only when `APP_ENV=development` and
  `SEED_DATA=true`.
- **Production (`docker-compose.prod.yml`)** uses images from
  `ghcr.io/sethayous/e-commerce-*` built by CD, runs Caddy on ports 80/443,
  keeps all data services internal, persists data in named volumes, and runs
  `api`, `worker`, `beat`, `ml-worker`, and production `frontend`. The API
  production command is Gunicorn with Uvicorn workers (not reload).
- **Routing contract (`docker/Caddyfile`)**: Caddy serves `/health`,
  `/health/*`, `/docs`, `/docs/*`, `/redoc`, `/openapi.json`, `/static/*`, and
  `/api/v1`, `/api/v1/*` directly from the API. Browser `/api/*` calls (without
  `/v1`) and all other paths go to Next.js, whose rewrite adds the API version
  prefix. Canonical API/webhook URLs use `/api/v1/...`. The Caddy site adds
  HSTS (`max-age=31536000; includeSubDomains`), `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy`,
  `Permissions-Policy`, and removes server/powered-by headers while preserving
  the Next.js CSP on frontend responses.
- **CI (`.github/workflows/ci.yml`)** runs backend checks on Python 3.13
  (`ruff`, `scripts/verify_backend.py`, `pytest` with coverage) and frontend
  checks on Node 24 (`npm ci`, type-check, lint, test, build).
- **CD (`.github/workflows/cd.yml`)** runs after successful CI on `main` or via
  `workflow_dispatch`, builds/pushes the five production images to GHCR with
  SHA tags (and `latest` on `main`), then optionally deploys over SSH when
  `DEPLOY_HOST`/`DEPLOY_USER`/`DEPLOY_SSH_KEY` are configured. See
  [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) for server setup, rollback, and
  temporary Cloudflare Quick Tunnel testing.

## 6. Seeding and assets

- `scripts/seed_all.py` creates deterministic demo data (admin, 10 vendors,
  10 customers, categories, 100 products with 700 variants, coupons, demo
  activity) and is idempotent. `--reset` wipes application data (development
  only). `scripts/append_seed_data.py` adds additional non-duplicated batches.
- `scripts/seed_assets.py` creates category/store SVG artwork and fetches
  product photos from Wikimedia Commons when `SEED_DOWNLOAD_IMAGES=true`,
  falling back to generated SVGs when offline. Checked-in 900x900 JPEG seed
  product images live in `app/static/seed/products/`; sources and licenses are
  listed in [`docs/SEED_IMAGE_CREDITS.md`](SEED_IMAGE_CREDITS.md).
- Other operational scripts: `seed_categories.py`, `seed_products_data.py`,
  `seed_vendors_data.py`, `seed_customers_data.py`, `seed_coupons.py`,
  `seed_demo_activity.py`, `setup_elasticsearch.py`,
  `train_recommendations.py`, `check_health.py`, and `verify_backend.py`.

## 7. Testing and tooling

- `pytest.ini` sets `testpaths = app/tests` and `asyncio_mode = auto`.
  `app/tests/conftest.py` sets test environment defaults before app imports;
  unit/integration tests use in-memory SQLite via `aiosqlite` and do not need
  Docker, PostgreSQL, Redis, RabbitMQ, Elasticsearch, or Stripe. External
  clients are patched/mocked. Portable ORM types and variant-based cart/order
  fixtures are required.
- Backend tooling: `.python-version` pins Python 3.13; `requirements/*.in` are
  the tracked dependency source lists, compiled with `pip-compile` (Python
  3.13) into `requirements/*.txt`. Do not edit compiled files by hand; update
  `.in` files and regenerate all affected `.txt` files. `ruff` is used for
  linting.
- Frontend tooling: Node 24, `npm ci` (honoring `package-lock.json`), and
  `npm run check` for the full type-check + lint + test + build sequence.
- Environment templates: `.env.example` (development) and
  `.env.production.example` (production). List-valued settings such as
  `BACKEND_CORS_ORIGINS` and `ALLOWED_HOSTS` must be single-quoted JSON arrays
  in `.env` files.
