#!/usr/bin/env bash
# Restore the exact pre-upgrade application image set; never downgrade the database.
set -Eeuo pipefail
umask 077

REPO_DIR=/home/ubuntu/NOVA-AI
ENV_FILE=/etc/nova-ai/.env
STATE_FILE=${1:-}
die() { echo "STOP: $*" >&2; exit 1; }

[[ "$EUID" -eq 0 ]] || die "Run with sudo: sudo bash infrastructure/docker/rollback-existing.sh /var/backups/nova-ai-upgrades/<state>.env"
[[ -n "$STATE_FILE" && ! -L "$STATE_FILE" && -f "$STATE_FILE" ]] || die "Supply the root-owned pre-upgrade state file"
[[ "$(stat -c '%U:%G:%a' "$STATE_FILE")" == "root:root:600" ]] || die "State file must be root:root mode 0600"
[[ "$(stat -c '%U:%G:%a' "$ENV_FILE")" == "root:root:600" ]] || die "Production env file must be root:root mode 0600"

value() {
  local key=$1 count
  count=$(grep -c "^$key=" "$STATE_FILE" || true)
  [[ "$count" == 1 ]] || die "Missing or duplicate state key: $key"
  sed -n "s/^$key=//p" "$STATE_FILE"
}
set_env_values() {
  python3 "$REPO_DIR/infrastructure/docker/update-env-values.py" "$ENV_FILE" "$@"
}

PREVIOUS_TAG=$(value PREVIOUS_TAG)
API_IMAGE=$(value API_IMAGE)
WEB_IMAGE=$(value WEB_IMAGE)
GATEWAY_IMAGE=$(value GATEWAY_IMAGE)
DISCOVERY_IMAGE=$(value DISCOVERY_IMAGE)
MAIL_IMAGE=$(value MAIL_IMAGE)
MIGRATE_IMAGE=$(value MIGRATE_IMAGE)
DB_CONTAINER_ID=$(value DB_CONTAINER_ID)
REDIS_CONTAINER_ID=$(value REDIS_CONTAINER_ID)
INGRESS_CONTAINER_ID=$(value INGRESS_CONTAINER_ID)
CADDY_CONTAINER_ID=$(value CADDY_CONTAINER_ID)

valid_image() {
  [[ "$1" =~ ^ghcr[.]io/mohammedemad333/nova-ai-(api|web|gateway):[0-9a-f]{40}$ ]]
}
for image in "$API_IMAGE" "$WEB_IMAGE" "$GATEWAY_IMAGE" "$DISCOVERY_IMAGE" "$MAIL_IMAGE" "$MIGRATE_IMAGE"; do
  valid_image "$image" || die "Invalid image reference in rollback state"
  docker image inspect "$image" >/dev/null || die "Required rollback image is not present locally: $image"
done
[[ "$PREVIOUS_TAG" =~ ^[0-9a-f]{40}$ ]] || die "Invalid previous tag"
[[ "$(docker inspect --format '{{.Id}}' nova-ai-db-1)" == "$DB_CONTAINER_ID" ]] || die "PostgreSQL container changed since upgrade"
[[ "$(docker inspect --format '{{.Id}}' nova-ai-redis-1)" == "$REDIS_CONTAINER_ID" ]] || die "Redis container changed since upgrade"
[[ "$(docker inspect --format '{{.Id}}' nova-ai-ingress-1)" == "$INGRESS_CONTAINER_ID" ]] || die "Ingress container changed since upgrade"
[[ "$(docker inspect --format '{{.Id}}' caddy)" == "$CADDY_CONTAINER_ID" ]] || die "Caddy container changed since upgrade"
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-db-1)" == healthy ]] || die "PostgreSQL is not healthy"
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-redis-1)" == healthy ]] || die "Redis is not healthy"

revision=$(docker exec nova-ai-db-1 psql -U nova -d nova -Atc 'SELECT version_num FROM alembic_version')
previous_count=$(grep -c "^PREVIOUS_DB_REVISION=" "$STATE_FILE" || true)
if [[ "$previous_count" == 0 ]]; then
  # State files written before PREVIOUS_DB_REVISION existed always came from 0005 or earlier.
  [[ "$revision" != 0006 && "$revision" != 0007 ]] || die "Revision $revision is active. Follow the documented owner-approved recovery to 0005 before restoring a 0005 image."
  [[ "$revision" == 0005 || "$revision" == 0004 || "$revision" == 0003 ]] || die "Unexpected database revision: $revision"
else
  PREVIOUS_DB_REVISION=$(value PREVIOUS_DB_REVISION)
  [[ "$PREVIOUS_DB_REVISION" =~ ^000[3-7]$ ]] || die "Invalid previous database revision in rollback state"
  [[ "$revision" == "$PREVIOUS_DB_REVISION" ]] || die "Revision $revision is active but the previous release expects $PREVIOUS_DB_REVISION. Follow the documented owner-approved recovery before restoring the previous images."
fi

cd "$REPO_DIR"
compose=(docker compose -p nova-ai --env-file "$ENV_FILE" -f compose.yaml -f compose.production.yaml)

set_env_values \
  "NOVA_IMAGE_TAG=$PREVIOUS_TAG" \
  "NOVA_API_IMAGE_TAG=${API_IMAGE##*:}" \
  "NOVA_MIGRATE_IMAGE_TAG=${MIGRATE_IMAGE##*:}" \
  "NOVA_DISCOVERY_IMAGE_TAG=${DISCOVERY_IMAGE##*:}" \
  "NOVA_MAIL_IMAGE_TAG=${MAIL_IMAGE##*:}" \
  "NOVA_GATEWAY_IMAGE_TAG=${GATEWAY_IMAGE##*:}" \
  "NOVA_WEB_IMAGE_TAG=${WEB_IMAGE##*:}"

"${compose[@]}" config -q
"${compose[@]}" config --format json | python3 -c '
import json
import sys

config = json.load(sys.stdin)
expected = dict(zip(
    ("api", "web", "gateway", "discovery", "mail", "migrate"),
    sys.argv[1:],
    strict=True,
))
for name, image in expected.items():
    actual = config["services"][name]["image"]
    if actual != image:
        raise SystemExit(f"rollback image mismatch for {name}: {actual}")
' "$API_IMAGE" "$WEB_IMAGE" "$GATEWAY_IMAGE" "$DISCOVERY_IMAGE" "$MAIL_IMAGE" "$MIGRATE_IMAGE"

echo "Rolling back application containers only. Database schema remains at revision $revision."
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 gateway
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 discovery
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 api
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 mail
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 web

[[ "$(docker inspect --format '{{.Id}}' nova-ai-db-1)" == "$DB_CONTAINER_ID" ]] || die "PostgreSQL container changed during rollback"
[[ "$(docker inspect --format '{{.Id}}' nova-ai-redis-1)" == "$REDIS_CONTAINER_ID" ]] || die "Redis container changed during rollback"
[[ "$(docker inspect --format '{{.Id}}' nova-ai-ingress-1)" == "$INGRESS_CONTAINER_ID" ]] || die "Ingress container changed during rollback"
[[ "$(docker inspect --format '{{.Id}}' caddy)" == "$CADDY_CONTAINER_ID" ]] || die "Caddy container changed during rollback"

for service in api discovery mail gateway web; do
  [[ "$(docker inspect --format '{{.State.Running}}' "nova-ai-$service-1")" == true ]] || die "Rollback service is not running: $service"
done
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-db-1)" == healthy ]] || die "PostgreSQL is unhealthy after rollback"
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-redis-1)" == healthy ]] || die "Redis is unhealthy after rollback"
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-api-1)" == healthy ]] || die "API is unhealthy after rollback"
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-web-1)" == healthy ]] || die "Web is unhealthy after rollback"
[[ "$(docker inspect --format '{{.State.Health.Status}}' nova-ai-gateway-1)" == healthy ]] || die "Gateway is unhealthy after rollback"

curl --fail --silent --show-error http://127.0.0.1:8201/api/health/ready >/dev/null
curl --fail --silent --show-error --output /dev/null http://127.0.0.1:8200/
"${compose[@]}" ps
echo "ROLLBACK=PASS"
echo "DATABASE_REVISION=$revision (not downgraded)"
