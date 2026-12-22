#!/usr/bin/env bash
# Pull the images published by CD and roll the production Docker Compose stack.
#
# Invoked on the deployment host by .github/workflows/cd.yml with IMAGE_PREFIX
# and IMAGE_TAG in the environment. Can also be run manually from the deploy
# directory after setting IMAGE_PREFIX/IMAGE_TAG.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

: "${IMAGE_PREFIX:?IMAGE_PREFIX is required}"
: "${IMAGE_TAG:?IMAGE_TAG is required}"

if [[ ! -f .env ]]; then
  echo "Missing production environment file: ${ROOT_DIR}/.env" >&2
  echo "Copy .env.production.example to .env, fill in production values, and run chmod 600 .env." >&2
  exit 1
fi

if [[ ! -f docker-compose.prod.yml || ! -f docker/Caddyfile ]]; then
  echo "Missing production deployment files in ${ROOT_DIR}" >&2
  exit 1
fi

if grep -Eq '^[A-Za-z_][A-Za-z0-9_]*=.*replace-with' .env \
  || grep -Eq '^SITE_ADDRESS=example\.com[[:space:]]*$' .env; then
  echo "The production .env still contains template placeholder values (replace-with / example.com)." >&2
  echo "Set real secrets and your real SITE_ADDRESS before deploying." >&2
  exit 1
fi

COMPOSE=(docker compose --env-file .env -f docker-compose.prod.yml)

echo "==> Validating production compose configuration"
"${COMPOSE[@]}" config >/dev/null

previous_tag=""
api_container="$("${COMPOSE[@]}" ps -q api 2>/dev/null || true)"
if [[ -n "${api_container}" ]]; then
  previous_image="$(docker inspect --format '{{.Config.Image}}' "${api_container}" 2>/dev/null || true)"
  if [[ "${previous_image}" == *:* ]]; then
    previous_tag="${previous_image##*:}"
  fi
fi

echo "==> Pulling images for ${IMAGE_TAG}"
"${COMPOSE[@]}" pull

echo "==> Starting production services"
"${COMPOSE[@]}" up -d --remove-orphans

wait_for_api() {
  local attempt
  for attempt in $(seq 1 36); do
    if "${COMPOSE[@]}" exec -T api \
      curl -fsS http://127.0.0.1:8000/health/ready >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  return 1
}

wait_for_frontend() {
  local attempt
  for attempt in $(seq 1 24); do
    if "${COMPOSE[@]}" exec -T frontend \
      node -e "fetch('http://127.0.0.1:3000/placeholder-product.png').then((r) => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))" >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  return 1
}

rollback() {
  if [[ -z "${previous_tag}" || "${previous_tag}" == "${IMAGE_TAG}" ]]; then
    echo "No previous image tag available for automatic rollback." >&2
    return 0
  fi
  echo "==> Rolling back to previous image tag ${previous_tag}" >&2
  IMAGE_TAG="${previous_tag}" "${COMPOSE[@]}" up -d --remove-orphans >&2 || true
}

if ! wait_for_api; then
  echo "API did not become ready in time. Recent API logs:" >&2
  "${COMPOSE[@]}" logs --tail=100 api >&2 || true
  rollback
  exit 1
fi

if ! wait_for_frontend; then
  echo "Frontend did not become healthy in time. Recent frontend logs:" >&2
  "${COMPOSE[@]}" logs --tail=100 frontend >&2 || true
  rollback
  exit 1
fi

echo "==> Deployment healthy (${IMAGE_TAG})"
"${COMPOSE[@]}" ps
