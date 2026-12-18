#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
BACKUP_DIR="${BACKUP_DIR:-$ROOT_DIR/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
output="$BACKUP_DIR/opspilot-${stamp}.dump"
tmp="${output}.partial"
trap 'rm -f "$tmp"' EXIT

docker compose -f docker-compose.prod.yml exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$tmp"
test -s "$tmp"
mv "$tmp" "$output"
chmod 600 "$output"
find "$BACKUP_DIR" -type f -name 'opspilot-*.dump' -mtime "+$RETENTION_DAYS" -delete
printf 'Backup created: %s\n' "$output"
