#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo "Usage: $0 /absolute/or/relative/path/to/opspilot-backup.dump" >&2
  exit 2
fi
if [[ "${CONFIRM_DATABASE_RESTORE:-}" != "YES" ]]; then
  echo "This overwrites the current OpsPilot database. Set CONFIRM_DATABASE_RESTORE=YES to proceed." >&2
  exit 1
fi

# Restore only after taking a fresh backup and stopping application writers.
docker compose -f docker-compose.prod.yml stop backend frontend
trap 'docker compose -f docker-compose.prod.yml start backend frontend' EXIT
docker compose -f docker-compose.prod.yml exec -T db \
  sh -c 'dropdb -U "$POSTGRES_USER" --if-exists "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" -O "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose -f docker-compose.prod.yml exec -T db \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges' < "$1"
echo "Database restore completed. Application containers will be started by the exit handler."
