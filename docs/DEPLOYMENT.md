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
  `/docs/*`, `/redoc`, `/openapi.json`, and `/static/*` to the API, and sends
  everything else — including `/api/*` — to the frontend.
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
  an HTTP test).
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
  domain and the `/api/v1/...` paths.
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
| Caddy cannot issue a certificate | Verify DNS points at the server, ports 80/443 are reachable, and `SITE_ADDRESS` is the real domain |
| API container restarts | `docker compose ... logs api`; check `SECRET_KEY` is not a placeholder, passwords match their data services, and migrations succeeded |
| Frontend is up but `/api/...` returns 404 | Confirm Caddy routes `/api/*` to `frontend:3000` and the frontend runs with `API_URL=http://api:8000/api/v1` |
| GHCR pull denied | Package visibility/PAT for manual pulls, or confirm the deploy job completed its GHCR login step |
| Deploy health check fails | The script prints recent API/frontend logs and attempts rollback to the previous API image tag |
