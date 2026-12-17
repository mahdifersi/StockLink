#!/usr/bin/env sh
# Backup PostgreSQL (custom format) + media volumes of the running Compose stack. Read-only for the stack.
# Usage (repo root): sh infra/backup.sh [backups-dir]     → backups/<UTC timestamp>/{db.dump,media.tgz,private_media.tgz,SHA256SUMS}
set -eu
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep container paths untouched
OUT_ROOT="${1:-backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$OUT_ROOT/$STAMP"
PROJECT="${COMPOSE_PROJECT_NAME:-stocklink}"
mkdir -p "$OUT"
ABS_OUT="$(cd "$OUT" && (pwd -W 2>/dev/null || pwd))"  # pwd -W: Windows path for Docker Desktop

echo "→ base de données"
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner' > "$OUT/db.dump"

for vol in media private_media; do
  echo "→ volume $vol"
  docker run --rm -v "${PROJECT}_${vol}:/src:ro" -v "$ABS_OUT:/out" alpine:3.20 \
    tar czf "/out/${vol}.tgz" -C /src .
done

(cd "$OUT" && sha256sum db.dump media.tgz private_media.tgz > SHA256SUMS)
echo "Sauvegarde terminée : $OUT"
ls -l "$OUT"
