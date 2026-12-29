# Deployment

Production runs the Docker Compose stack in `docker-compose.prod.yml` on a
single Linux host. Images are built and published to GitHub Container Registry
(GHCR) by GitHub Actions, then a deployment job connects over SSH and rolls the
stack to the exact commit SHA that passed CI.

## Pipeline overview

1. **CI** (`.github/workflows/ci.yml`) runs on pushes and pull requests for
   `main`, `laptop`, and `desktop`, and on manual dispatch:
   - `Backend (Python 3.13)` — `ruff`, `scripts/verify_backend.py`, `pytest`
   - `Frontend (Node 24)` — `npm ci`, type-check, lint, tests, build
2. **CD** (`.github/workflows/cd.yml`) starts after a successful CI run on a
   `main` push, or manually from the Actions tab.
3. **Prepare** resolves the target commit, verifies CI is green for manual
   dispatches, and checks whether the required SSH secrets exist.
4. **Build** builds and pushes five images to GHCR, tagged with the full commit
   SHA (plus `latest` for `main` deployments):
   - `ghcr.io/<owner>/<repo>-api`
   - `ghcr.io/<owner>/<repo>-worker`
   - `ghcr.io/<owner>/<repo>-beat`
   - `ghcr.io/<owner>/<repo>-ml-worker`
   - `ghcr.io/<owner>/<repo>-frontend` (production target)
5. **Deploy** activates only when `DEPLOY_HOST`, `DEPLOY_USER`, and
   `DEPLOY_SSH_KEY` repository secrets are configured. It uploads
   `docker-compose.prod.yml`, `docker/Caddyfile`, `scripts/deploy_remote.sh`,
   and `scripts/init_db.sql` to the server, logs the server in to GHCR with the
   workflow token, and runs `scripts/deploy_remote.sh`. That script pulls the
   SHA-tagged images, starts the stack, waits for API and frontend health, and
   rolls back to the previous API image tag if health checks fail.

Until the SSH secrets are added, CD still builds and publishes images to GHCR
and skips the deploy job with a notice.

## Production architecture

- **Caddy** is the only public service (ports 80 and 443, automatic HTTPS when
  `SITE_ADDRESS` is a real domain). It proxies `/health`, `/health/*`, `/docs`,
  `/docs/*`, `/redoc`, `/openapi.json`, `/static/*`, and `/api/v1`, `/api/v1/*`
  directly to the API. Browser requests to `/api/*` (for example
  `/api/products`) and all other paths go to the frontend. Canonical
  `/api/v1/*` URLs are therefore public and usable for payment webhooks and
  external API clients.
- **Frontend** runs the Next.js standalone server with
  `NEXT_PUBLIC_API_URL=/api` baked into the image and runtime
  `API_URL=http://api:8000/api/v1`. Next.js rewrites `/api/*` to
  `http://api:8000/api/v1/*`. Keep `/api/*` routed to the frontend; proxying it
  directly from Caddy to the API would drop the `/api/v1` prefix.
- **API** runs migrations automatically on startup (`RUN_MIGRATIONS=true`).
  Development seed data is not run in production (`SEED_DATA=false`).
- **Worker, beat, and ml-worker** share the backend image environment variables
  and connect to internal `postgres`, `redis`, `rabbitmq`, and `elasticsearch`
  services. Those data services are not published on the host.
- Persistent data lives in named Docker volumes: `postgres_data`, `redis_data`,
  `rabbitmq_data`, `elasticsearch_data`, `ml_artifacts`, `beat_schedule`,
  `uploads_products`, `uploads_profiles`, `uploads_vendor_qr`, `caddy_data`,
  and `caddy_config`.
- `scripts/init_db.sql` (PostgreSQL extensions `pg_trgm` and `unaccent`) is
  mounted into the Postgres entrypoint and runs only when the Postgres data
  volume is first initialized.

## Temporary testing without a server

You can exercise the production stack before renting or provisioning a server.
The full Compose stack needs PostgreSQL, Redis, RabbitMQ, Elasticsearch, Celery
worker/beat, and the ML worker, so free application PaaS tiers (single web
service + managed database) are not a good fit.

### Option A: Local production stack + free Cloudflare Quick Tunnel

Runs the same production Compose stack and images on your computer and exposes
it through a temporary `https://<random>.trycloudflare.com` URL. Your computer
must stay on while testing, and the URL changes each time the tunnel restarts.
This validates the production images, Caddy routing, HTTPS, API rewrites, and
payments redirects, but not the GitHub SSH deployment job.

1. Build the five production images locally from the repository root (or use
   the GHCR images published by CD after logging in with a `read:packages` PAT):

   ```bash
   docker build -f docker/Dockerfile.api -t local/phsarkhmer-api:prodtest .
   docker build -f docker/Dockerfile.worker -t local/phsarkhmer-worker:prodtest .
   docker build -f docker/Dockerfile.beat -t local/phsarkhmer-beat:prodtest .
   docker build -f docker/Dockerfile.ml -t local/phsarkhmer-ml-worker:prodtest .
   docker build -f docker/Dockerfile.frontend --target production -t local/phsarkhmer-frontend:prodtest .
   ```

2. Create a temporary stack directory containing the deployment layout:

   ```bash
   mkdir -p /tmp/phsarkhmer-prod/docker /tmp/phsarkhmer-prod/scripts
   cp docker-compose.prod.yml /tmp/phsarkhmer-prod/
   cp docker/Caddyfile /tmp/phsarkhmer-prod/docker/
   cp scripts/init_db.sql /tmp/phsarkhmer-prod/scripts/
   cp .env.production.example /tmp/phsarkhmer-prod/.env
   ```

   On Windows, use any temporary folder (for example under `%TEMP%`) with the
   same files.

3. Edit `.env` in that directory:

   - Replace all secrets/passwords and `SITE_ADDRESS=:80` (plain HTTP locally;
     Cloudflare terminates HTTPS at its edge).
   - Set `IMAGE_PREFIX=local/phsarkhmer` and `IMAGE_TAG=prodtest`.

4. Start the stack and confirm the local health endpoint works:

   ```bash
   cd /tmp/phsarkhmer-prod
   docker compose --env-file .env -f docker-compose.prod.yml up -d
   curl -fsS http://localhost/health/ready
   ```

5. Install `cloudflared` and start a Quick Tunnel to Caddy:

   ```bash
   cloudflared tunnel --url http://localhost:80
   ```

   Copy the generated `https://<random>.trycloudflare.com` URL. Add its hostname
   (without `https://`) to `ALLOWED_HOSTS`, and set `BACKEND_CORS_ORIGINS`,
   `FRONTEND_URL`, and `BACKEND_URL` to that URL, for example:

   ```env
   FRONTEND_URL=https://random-words-1234.trycloudflare.com
   BACKEND_URL=https://random-words-1234.trycloudflare.com
   BACKEND_CORS_ORIGINS='["https://random-words-1234.trycloudflare.com"]'
   ALLOWED_HOSTS='["localhost","127.0.0.1","api","random-words-1234.trycloudflare.com"]'
   ```

   Recreate the API so it picks up the new env values, then test through the
   public URL:

   ```bash
   docker compose --env-file .env -f docker-compose.prod.yml up -d api
   curl -fsS https://random-words-1234.trycloudflare.com/health/ready
   curl -fsS https://random-words-1234.trycloudflare.com/
   curl -fsS https://random-words-1234.trycloudflare.com/api/v1/categories
   curl -fsS https://random-words-1234.trycloudflare.com/api/categories
   ```

   For Stripe webhooks on localhost, `stripe listen --forward-to
   http://localhost/api/v1/payments/webhooks/stripe` works without a public
   URL. ABA PayWay and other provider callbacks need the tunnel URL (or a named
   Cloudflare Tunnel on your own domain for a stable URL).

6. Stop and remove the test stack when finished:

   ```bash
   docker compose --env-file .env -f docker-compose.prod.yml down -v --remove-orphans
   ```

### Option B: Disposable cloud VM (tests the real CD pipeline)

To validate the actual GitHub Actions → SSH → GHCR deployment path, use a
temporary x86_64 Ubuntu VM with at least 4 GB RAM and 2 vCPUs:

- Free/credit options: GitHub Student Developer Pack credits (DigitalOcean,
  Azure, etc.) or Oracle Cloud Always Free. Oracle's Always Free Ampere A1 VM
  is ARM64; CD currently publishes `linux/amd64` images only, so use an x86_64
  VM or add multi-arch builds to CD first.
- Hourly options: DigitalOcean, Hetzner, Vultr, or similar 4 GB droplets;
  destroy the server after testing so you pay only for the hours used.

Then follow sections 1–3 below: install Docker Engine + Compose, open ports
22/80/443, create `/opt/phsarkhmer/.env` (`chmod 600`), and configure the
`DEPLOY_HOST`, `DEPLOY_USER`, and `DEPLOY_SSH_KEY` GitHub secrets (plus
`PRODUCTION_URL` if you want the automatic smoke test). If you do not have a
domain, either use `SITE_ADDRESS=:80` for plain-HTTP testing or point Caddy at
a wildcard-DNS hostname such as `<public-ip>.sslip.io` for automatic HTTPS and
add it to `ALLOWED_HOSTS`/`BACKEND_CORS_ORIGINS`. Trigger **CD** manually (or
merge to `main`), run the checks, then delete the VM and revoke the deploy key.

## 1. Server prerequisites

You need a Linux server with:

- Docker Engine and the Docker Compose v2 plugin (`docker compose version`).
- `bash` and `curl` available to the deployment user.
- SSH access for the deployment user, and permission to run Docker (for
  example, membership in the `docker` group or root).
- Inbound TCP 22 (or your custom SSH port), 80, and 443 open in the firewall.
- A DNS `A` and/or `AAAA` record for your domain pointing at the server if you
  want Caddy to obtain TLS certificates automatically.
- Roughly 4 GB of RAM recommended for the full stack (Elasticsearch is limited
  to `-Xms512m -Xmx512m` by default).

Illustrative Ubuntu setup:

```bash
# Install Docker Engine and the Compose plugin using Docker's official instructions.
# Then:
sudo mkdir -p /opt/phsarkhmer
sudo chown deploy:deploy /opt/phsarkhmer   # if using a non-root deploy user
```

The workflow's default `DEPLOY_PATH` is `/opt/phsarkhmer`. The deployment user
must be able to create `docker/` and `scripts/` inside that directory.

## 2. Prepare the server `.env`

The server keeps its own production configuration in
`/opt/phsarkhmer/.env`. It is never committed and is never overwritten by CD.

From your local checkout, copy the template to the server:

```bash
scp .env.production.example deploy@your-server:/opt/phsarkhmer/.env
```

Then on the server, replace every placeholder and lock down permissions:

```bash
ssh deploy@your-server
chmod 600 /opt/phsarkhmer/.env
```

Required changes:

- `SECRET_KEY`: generate with
  `python3 -c "import secrets; print(secrets.token_hex(32))"` (64 hex chars).
- `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `RABBITMQ_PASSWORD`: strong, unique
  passwords. Hex or alphanumeric values avoid shell quoting surprises. Note
  that changing `POSTGRES_PASSWORD` after the Postgres volume already exists
  does not rotate the password inside PostgreSQL.
- `SITE_ADDRESS`: your domain (for example `shop.example.com`) for automatic
  HTTPS. Use `SITE_ADDRESS=:80` only for plain-HTTP testing by IP or when
  another TLS terminator sits in front.
- `FRONTEND_URL` and `BACKEND_URL`: `https://your-domain` (or `http://...` for
  an HTTP test). These origins, together with `BACKEND_CORS_ORIGINS`, are
  trusted for cookie-authenticated login/refresh/logout requests; a mismatched
  frontend origin returns `403`.
- `REFRESH_COOKIE_SECURE=true` (forced automatically in production) keeps the
  refresh-token cookie HTTPS-only. The cookie is `HttpOnly`, `SameSite=lax`,
  scoped to `/api`, and survives the Next.js `/api` rewrite without exposing
  the token to browser JavaScript.
- `TRUSTED_PROXIES`: single-quoted JSON array of IPs/CIDRs allowed to supply
  `X-Forwarded-For`. The production template trusts private Docker network
  ranges because Caddy and the internal Next.js container proxy browser traffic
  to the API and only Caddy publishes public ports. Narrow this to your
  deployed Docker subnet if you configure one explicitly; never expose the API
  port publicly or trust a range that includes untrusted clients.
- `LOGIN_THROTTLE_ENABLED=true` enables Redis-backed failed-login throttling;
  defaults are 5 failures per normalized email and 20 per resolved client IP
  within `LOGIN_FAILED_WINDOW_SECONDS=900`. Throttled requests receive `429`
  with `Retry-After`. The check fails open if Redis is unavailable, so monitor
  Redis health in production.
- Browser security headers come from Next.js (static CSP, `X-Frame-Options`,
  `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, no
  `X-Powered-By`) plus Caddy's global HSTS/header block. If you place another
  reverse proxy or CDN in front, preserve those headers and avoid introducing a
  second conflicting CSP; keep the deploy templates' `TRUSTED_PROXIES` ranges
  aligned with the actual proxy network. Uploaded images are validated as
  JPEG/PNG/WebP up to 5 MB before storage; replaced vendor avatar/KHQR files
  are removed only after the database transaction commits.
- `EXPOSE_TRACEBACKS=false`: stack traces are always logged server-side, but
  returned in `500` responses only when this is explicitly enabled in
  `development`/`test`. Startup rejects `true` in staging/production.
- `BACKEND_CORS_ORIGINS` and `ALLOWED_HOSTS`: single-quoted JSON arrays. Keep
  `localhost`, `127.0.0.1`, and `api` in `ALLOWED_HOSTS` so container health
  checks and internal requests work, and add your public domain:
  ```env
  BACKEND_CORS_ORIGINS='["https://shop.example.com"]'
  ALLOWED_HOSTS='["localhost","127.0.0.1","api","shop.example.com"]'
  ```
- `DOCS_ENABLED=false` in production unless you intentionally want `/docs`,
  `/redoc`, and `/openapi.json` exposed. Set it to `true` temporarily if needed.
- Backend payment keys and webhook secrets (`STRIPE_SECRET_KEY`,
  `STRIPE_WEBHOOK_SECRET`, `PAYPAL_CLIENT_SECRET`, `ABA_PAYWAY_API_KEY`, etc.)
  belong only in this `.env`. Configure provider webhook URLs using your public
  domain and the canonical `/api/v1/...` paths, for example
  `https://shop.example.com/api/v1/payments/webhooks/stripe` and
  `https://shop.example.com/api/v1/payments/webhooks/aba-payway`. Verified
  webhook deliveries are deduplicated in `payment_webhook_events` (added by
  Alembic revision `9c4f2b7a1d68`); duplicate replays receive `200` with
  `"duplicate": true`. Alembic revision `5f8a2c4d7e91` adds
  `orders.idempotency_key` and `coupon_redemptions` for checkout idempotency and
  per-customer coupon limits; Alembic revision `b6d8f1a3c5e7` adds
  `users.token_version`, `chatbot_conversations.guest_token_hash`,
  `behavior_events.dedupe_key`, and `review_helpful_votes` (and makes chatbot
  `session_id` unique after renaming duplicate rows). Keep the Celery `beat` and
  `worker` services running so `expire-stale-unpaid-orders` can cancel stale
  unpaid orders. The API entrypoint applies all migrations on start when
  `RUN_MIGRATIONS=true`.
- Stale unpaid-order expiry settings: `UNPAID_ORDER_EXPIRY_ENABLED=true`,
  `UNPAID_ORDER_EXPIRY_MINUTES=60` (order age cutoff),
  `UNPAID_ORDER_EXPIRY_BATCH_SIZE=100`, and
  `UNPAID_ORDER_EXPIRY_INTERVAL_MINUTES=15` (beat interval). Set the enabled
  flag to `false` to disable the task without stopping beat or worker. Expiry
  only cancels unfulfilled unpaid orders and restores stock and coupon usage.
- `SMTP_*` and Firebase settings if you use email or push notifications.
- `IMAGE_PREFIX` defaults to `ghcr.io/sethayous/e-commerce`; CD overrides it
  together with `IMAGE_TAG` on every deployment. `IMAGE_TAG=latest` allows a
  manual `docker compose` run when needed.

The deploy script refuses to run if `.env` is missing or still contains
`replace-with` placeholders or `SITE_ADDRESS=example.com`.

## 3. Configure GitHub

Repository settings → **Secrets and variables → Actions**.

### Secrets (required for SSH deployment)

| Secret | Required | Description |
| --- | --- | --- |
| `DEPLOY_HOST` | Yes | Server hostname or IP address |
| `DEPLOY_USER` | Yes | SSH user with Docker access |
| `DEPLOY_SSH_KEY` | Yes | Private SSH key (full PEM/OpenSSH contents) whose public key is in the server user's `~/.ssh/authorized_keys` |
| `DEPLOY_KNOWN_HOSTS` | Recommended | Output of `ssh-keyscan -p <port> -H <host>` for strict host key pinning; if omitted, the workflow trusts the key scanned during the run |
| `DEPLOY_PORT` | No | SSH port, default `22` |
| `DEPLOY_PATH` | No | Deployment directory, default `/opt/phsarkhmer` |

### Variables (optional, public build/runtime configuration)

| Variable | Description |
| --- | --- |
| `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` | Bake Stripe publishable key into the frontend image |
| `NEXT_PUBLIC_PAYPAL_CLIENT_ID` | Bake PayPal client ID into the frontend image |
| `PRODUCTION_URL` | Public base URL (for example `https://shop.example.com`); when set, CD runs public smoke checks against `/health/ready`, `/`, and `/api/categories` |

`NEXT_PUBLIC_*` values are compiled into the frontend image at build time.
Changing a repository variable does not retrigger a workflow; run CD manually
or push to `main` after changing it.

The deploy job uses the GitHub `production` environment. You can add required
reviewers or protection rules under **Settings → Environments → production**;
if the environment does not exist yet, GitHub creates it on the first deploy.

### GHCR visibility / manual pulls

The build job publishes packages with `GITHUB_TOKEN` and links them to the
repository with `org.opencontainers.image.source`. The deploy job logs the
server in to GHCR with the workflow token for the duration of the job.

For manual `docker compose pull` on the server outside a workflow run, either
make the five packages public in their GitHub package settings or run
`docker login ghcr.io` with a personal access token that has `read:packages`.
Image names are lowercase `ghcr.io/<owner>/<repo>-<service>`.

## 4. Deploy

Automatic: merge a pull request into `main`. When CI succeeds on the resulting
`main` push, CD builds the images and deploys them.

Manual: **Actions → CD → Run workflow**, optionally providing a branch, tag, or
full commit SHA in `ref` (default `main`). Manual runs verify that the latest
`CI` workflow run for the resolved commit completed successfully before
building and deploying. A manual dispatch from `main` also updates `latest`
tags; dispatching another ref only pushes SHA tags.

Manual rollback to an older commit that still has a green CI run:

- Run **CD** manually with `ref` set to the older commit SHA, or
- on the server (after `docker login ghcr.io` if needed):
  ```bash
  cd /opt/phsarkhmer
  IMAGE_PREFIX=ghcr.io/<owner>/<repo> IMAGE_TAG=<full-commit-sha> bash scripts/deploy_remote.sh
  ```

Automatic rollback on failed health checks restarts the previous API image tag,
but it does **not** downgrade database migrations. For schema-breaking releases,
prefer rolling forward or restoring a database backup.

## 5. Verify and operate

Public checks:

```bash
curl -fsS https://shop.example.com/health/ready
curl -fsS https://shop.example.com/
curl -fsS https://shop.example.com/api/v1/categories
curl -fsS https://shop.example.com/api/categories
```

Useful server commands (run from `/opt/phsarkhmer`):

```bash
COMPOSE="docker compose --env-file .env -f docker-compose.prod.yml"

$COMPOSE ps
$COMPOSE logs -f api
$COMPOSE logs --tail=100 worker beat ml-worker
$COMPOSE exec api alembic current
$COMPOSE exec api alembic upgrade head
$COMPOSE exec ml-worker python scripts/train_recommendations.py
$COMPOSE exec api python scripts/setup_elasticsearch.py --init --reindex
```

Notes:

- CD overwrites `docker-compose.prod.yml`, `docker/Caddyfile`,
  `scripts/deploy_remote.sh`, and `scripts/init_db.sql` on each deployment.
  Make persistent changes in git, not only on the server. `.env` is untouched.
- Do not run `scripts/seed_all.py --reset` or `docker compose down -v` in
  production; both are destructive.
- `scripts/setup_elasticsearch.py` is only needed if search indexing has not
  been initialized; the API starts even when Elasticsearch is unavailable.
- Back up `postgres_data` with `pg_dump` and also back up the upload volumes
  (`uploads_products`, `uploads_profiles`, `uploads_vendor_qr`), `ml_artifacts`,
  and `caddy_data` (TLS certificates/account data).

## 6. Troubleshooting

| Symptom | Checks |
| --- | --- |
| Deploy job skipped | `DEPLOY_HOST`, `DEPLOY_USER`, and `DEPLOY_SSH_KEY` secrets are all required |
| `Missing .../.env` in deploy step | Create `/opt/phsarkhmer/.env` from `.env.production.example`; CD only uploads stack files, not `.env` |
| Compose fails to parse `.env` list settings | Keep JSON-array values in single quotes, e.g. `ALLOWED_HOSTS='["localhost","127.0.0.1","api","shop.example.com"]'` |
| API returns `Invalid host header` / 400 | Add the public domain to `ALLOWED_HOSTS` and restart the API |
| All clients share one rate-limit bucket or audit IP shows the proxy address | Add Caddy/Next.js Docker CIDRs to `TRUSTED_PROXIES` and restart the API; confirm the API port stays internal |
| Caddy cannot issue a certificate | Verify DNS points at the server, ports 80/443 are reachable, and `SITE_ADDRESS` is the real domain |
| API container restarts | `docker compose ... logs api`; check `SECRET_KEY` is not a placeholder, passwords match their data services, and migrations succeeded |
| Frontend is up but `/api/...` returns 404 | Confirm Caddy routes `/api/*` to `frontend:3000` and the frontend runs with `API_URL=http://api:8000/api/v1` |
| External webhooks / `/api/v1/...` return 404 | Confirm Caddy routes `/api/v1` and `/api/v1/*` directly to `api:8000`; browser calls use `/api/*` through Next.js rewrites |
| GHCR pull denied | Package visibility/PAT for manual pulls, or confirm the deploy job completed its GHCR login step |
| Deploy health check fails | The script prints recent API/frontend logs and attempts rollback to the previous API image tag |
