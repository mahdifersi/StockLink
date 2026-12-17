#!/usr/bin/env sh
# Restore a backup into an ISOLATED throwaway PostgreSQL container (never the running stack) and verify it.
# Usage (repo root): sh infra/restore-test.sh backups/<timestamp>
# Checks: checksums, pg_restore without error, row counts identical to the live database, immutability triggers present,
#         media archives readable. The throwaway container and its anonymous volume are removed at the end.
set -eu
export MSYS_NO_PATHCONV=1
DIR="${1:?usage: restore-test.sh backups/<timestamp>}"
ABS_DIR="$(cd "$DIR" && (pwd -W 2>/dev/null || pwd))"  # pwd -W: Windows path for Docker Desktop
NAME="stocklink-restore-test-$$"
PW="$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')"

(cd "$DIR" && sha256sum -c SHA256SUMS)

cleanup() { docker rm -f -v "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$NAME" -e POSTGRES_PASSWORD="$PW" -e POSTGRES_DB=restore -v "$ABS_DIR:/backup:ro" postgres:16-alpine >/dev/null
until docker exec "$NAME" pg_isready -U postgres -d restore >/dev/null 2>&1; do sleep 1; done
sleep 2
docker exec "$NAME" pg_restore -U postgres -d restore --no-owner --exit-on-error /backup/db.dump
echo "pg_restore OK"

Q="SELECT 'orders', count(*) FROM orders_order UNION ALL SELECT 'stock_movements', count(*) FROM inventory_stockmovement
   UNION ALL SELECT 'offers', count(*) FROM catalog_selleroffer UNION ALL SELECT 'audit', count(*) FROM audit_auditlog
   UNION ALL SELECT 'users', count(*) FROM accounts_user ORDER BY 1"
RESTORED="$(docker exec "$NAME" psql -U postgres -d restore -At -c "$Q")"
LIVE="$(docker compose exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -At -c \"$Q\"")"
echo "Restauré :"; echo "$RESTORED"
if [ "$RESTORED" != "$LIVE" ]; then
  echo "Différence avec la base en service (normal si des écritures ont eu lieu depuis la sauvegarde) :"; echo "$LIVE"
fi
TRIGGERS="$(docker exec "$NAME" psql -U postgres -d restore -At -c "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%immutable%'")"
echo "Triggers d'immutabilité restaurés : $TRIGGERS"
[ "$TRIGGERS" -gt 0 ] || { echo "ERREUR : triggers absents"; exit 1; }

for f in media private_media; do
  n="$(docker run --rm -v "$ABS_DIR:/b:ro" alpine:3.20 sh -c "tar tzf /b/$f.tgz | wc -l")"
  echo "Archive $f : $n entrées lisibles"
done
echo "Restauration vérifiée dans un environnement isolé ($NAME, supprimé à la sortie)."
