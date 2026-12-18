#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "Missing $ROOT_DIR/.env. Copy .env.example and configure production secrets first." >&2
  exit 1
fi

: "${GHCR_IMAGE_PREFIX:?Set GHCR_IMAGE_PREFIX, e.g. ghcr.io/owner/opspilot}"
: "${IMAGE_TAG:?Set IMAGE_TAG to an immutable image tag (usually the Git SHA)}"

export GHCR_IMAGE_PREFIX IMAGE_TAG
echo "Pulling OpsPilot images: ${GHCR_IMAGE_PREFIX}: ${IMAGE_TAG}"
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d --remove-orphans

echo "Waiting for containers to become healthy..."
for attempt in $(seq 1 30); do
  unhealthy="$(docker compose -f docker-compose.prod.yml ps --format '{{.Name}} {{.State}} {{.Health}}' | grep -E 'unhealthy|starting' || true)"
  running="$(docker compose -f docker-compose.prod.yml ps --status running --services | wc -l | tr -d ' ')"
  if [[ -z "$unhealthy" && "$running" -ge 4 ]]; then
    echo "OpsPilot containers are running."
    docker compose -f docker-compose.prod.yml ps
    exit 0
  fi
  sleep 5
done

echo "Deployment did not reach a healthy state. Recent logs:" >&2
docker compose -f docker-compose.prod.yml logs --tail=100 >&2
exit 1
