#!/usr/bin/env bash
# Safely upgrade an existing NOVA Compose installation without touching shared services.
set -Eeuo pipefail
umask 077

REPO_DIR=/home/ubuntu/NOVA-AI
ENV_FILE=/etc/nova-ai/.env
TARGET_SHA=${NOVA_TARGET_SHA:-}
PREVIOUS_API_SHA=${NOVA_PREVIOUS_API_SHA:-}
PREVIOUS_OLD_SHA=${NOVA_PREVIOUS_AUX_SHA:-$PREVIOUS_API_SHA}
BACKUP_DIR=/home/ubuntu/nova-ai-backups
BACKUP_FILE=${NOVA_BACKUP_FILE:-}
BACKUP_SHA=${NOVA_BACKUP_SHA256:-}
API_DIGEST=${NOVA_API_DIGEST:-}
GATEWAY_DIGEST=${NOVA_GATEWAY_DIGEST:-}
WEB_DIGEST=${NOVA_WEB_DIGEST:-}
STATE_DIR=/var/backups/nova-ai-upgrades
DOCKER_CONFIG_DIR=
VERIFY_DIR=
BACKUP_PASSPHRASE=
STATE_FILE=

die() { echo "STOP: $*" >&2; exit 1; }
cleanup() {
  unset BACKUP_PASSPHRASE 2>/dev/null || true
  if [[ -n "$VERIFY_DIR" && -d "$VERIFY_DIR" ]]; then rm -rf -- "$VERIFY_DIR"; fi
  if [[ -n "$DOCKER_CONFIG_DIR" && -d "$DOCKER_CONFIG_DIR" ]]; then
    docker --config "$DOCKER_CONFIG_DIR" logout ghcr.io >/dev/null 2>&1 || true
    rm -rf -- "$DOCKER_CONFIG_DIR"
  fi
}
trap cleanup EXIT
log() { printf '\n===== %s =====\n' "$*"; }
container_id() {
  local service=$1 id
  id=$("${compose[@]}" ps -q "$service")
  [[ -n "$id" ]] || die "NOVA service is missing: $service"
  printf '%s' "$id"
}
service_image() {
  local service=$1 id
  id=$(container_id "$service")
  docker inspect --format '{{.Config.Image}}' "$id"
}
service_revision() {
  local service=$1 id image
  id=$(container_id "$service")
  image=$(docker inspect --format '{{.Image}}' "$id")
  docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image"
}
assert_same_container() {
  local name=$1 before=$2 after
  after=$(docker inspect --format '{{.Id}}' "$name")
  [[ "$before" == "$after" ]] || die "Protected container changed unexpectedly: $name"
}
set_env_values() {
  python3 "$REPO_DIR/infrastructure/docker/update-env-values.py" "$ENV_FILE" "$@"
}
set_image_tags() {
  local tag=$1
  set_env_values \
    "NOVA_IMAGE_TAG=$tag" \
    "NOVA_API_IMAGE_TAG=$tag" \
    "NOVA_MIGRATE_IMAGE_TAG=$tag" \
    "NOVA_DISCOVERY_IMAGE_TAG=$tag" \
    "NOVA_MAIL_IMAGE_TAG=$tag" \
    "NOVA_GATEWAY_IMAGE_TAG=$tag" \
    "NOVA_WEB_IMAGE_TAG=$tag"
}
check_image() {
  local image=$1 digest=$2
  docker image inspect "$image:$TARGET_SHA" >/dev/null
  docker image inspect "$image:$TARGET_SHA" --format '{{.Os}}/{{.Architecture}}' | grep -Fx 'linux/arm64' >/dev/null
  [[ "$(docker image inspect "$image:$TARGET_SHA" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" == "$TARGET_SHA" ]] || die "Image revision label mismatch: $image"
  docker image inspect "$image:$TARGET_SHA" --format '{{range .RepoDigests}}{{println .}}{{end}}' | grep -Fx "$image@$digest" >/dev/null || die "Image digest mismatch: $image"
}

[[ "$EUID" -eq 0 ]] || die "Run with sudo: sudo bash infrastructure/docker/upgrade-existing.sh"
for release in "$TARGET_SHA" "$PREVIOUS_API_SHA" "$PREVIOUS_OLD_SHA"; do
  [[ "$release" =~ ^[0-9a-f]{40}$ ]] || die "Supply reviewed target and previous application revisions"
done
for digest in "$API_DIGEST" "$GATEWAY_DIGEST" "$WEB_DIGEST"; do
  [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "Supply all three reviewed ARM64 image digests"
done
[[ "$(uname -m)" == aarch64 ]] || die "Production host must be ARM64"
[[ -d "$REPO_DIR/.git" ]] || die "Repository checkout is missing"
cd "$REPO_DIR"

origin=$(sudo -u ubuntu -H git -C "$REPO_DIR" remote get-url origin)
[[ "$origin" == "https://github.com/MohammedEmad333/NOVA-AI.git" || "$origin" == "git@github.com:MohammedEmad333/NOVA-AI.git" ]] || die "Unexpected Git origin"
[[ "$(sudo -u ubuntu -H git -C "$REPO_DIR" branch --show-current)" == main ]] || die "Checkout main first"
[[ -z "$(sudo -u ubuntu -H git -C "$REPO_DIR" status --porcelain)" ]] || die "Working tree is not clean"
sudo -u ubuntu -H git -C "$REPO_DIR" fetch --quiet origin main
[[ "$(sudo -u ubuntu -H git -C "$REPO_DIR" rev-parse HEAD)" == "$(sudo -u ubuntu -H git -C "$REPO_DIR" rev-parse origin/main)" ]] || die "Checkout is not the latest origin/main"
[[ "$TARGET_SHA" == "$(sudo -u ubuntu -H git -C "$REPO_DIR" rev-parse HEAD)" ]] || die "The reviewed target must match the checked-out main commit"

[[ -r "$ENV_FILE" ]] || die "Protected production env file is missing"
[[ "$(stat -c '%U:%G:%a' "$ENV_FILE")" == "root:root:600" ]] || die "Production env file must be root:root mode 0600"
[[ -n "$BACKUP_FILE" ]] || die "Set NOVA_BACKUP_FILE to the fresh encrypted backup path"
[[ "$BACKUP_SHA" =~ ^[0-9a-f]{64}$ ]] || die "Set NOVA_BACKUP_SHA256 to the 64-character backup checksum"
[[ ! -L "$BACKUP_FILE" && -f "$BACKUP_FILE" && -s "$BACKUP_FILE" ]] || die "Backup must be a regular non-symlink file"
BACKUP_FILE=$(realpath -e "$BACKUP_FILE")
[[ "$BACKUP_FILE" == "$BACKUP_DIR/"* ]] || die "Backup must be stored under $BACKUP_DIR"
[[ "$(stat -c '%U:%G:%a' "$BACKUP_FILE")" == "ubuntu:ubuntu:600" ]] || die "Backup file must be ubuntu:ubuntu mode 0600"
backup_age=$(( $(date +%s) - $(stat -c %Y "$BACKUP_FILE") ))
(( backup_age >= 0 && backup_age <= 86400 )) || die "Backup is older than 24 hours; create a fresh backup immediately before upgrade"
printf '%s  %s\n' "$BACKUP_SHA" "$BACKUP_FILE" | sha256sum --check --status || die "Encrypted backup checksum mismatch"
# Without the passphrase gpg cannot decrypt, so --list-packets always exits non-zero on a
# symmetric backup. Check the packet headers it prints; the passphrase-verified decrypt below
# checks the contents.
backup_packets=$(gpg --batch --pinentry-mode cancel --list-packets "$BACKUP_FILE" 2>/dev/null || true)
grep -q '^:symkey enc packet:' <<<"$backup_packets" || die "Backup is not a passphrase-encrypted GPG file"
grep -Eq '^:(encrypted data|aead encrypted) packet:' <<<"$backup_packets" || die "Backup is not a passphrase-encrypted GPG file"

log "CONFIRM OFF-HOST BACKUP"
echo "Compare the downloaded file's SHA-256 with:"
echo "$BACKUP_SHA"
read -r -p 'Type BACKUP VERIFIED OFF-HOST after confirming the downloaded copy: ' backup_confirmation
[[ "$backup_confirmation" == "BACKUP VERIFIED OFF-HOST" ]] || die "Off-host backup confirmation was not supplied"

compose=(docker compose -p nova-ai --env-file "$ENV_FILE" -f compose.yaml -f compose.production.yaml)
"${compose[@]}" config -q

expected_services=$(printf '%s\n' api capacity db discovery gateway ingress mail migrate redis web | sort)
actual_services=$("${compose[@]}" config --services | sort)
[[ "$actual_services" == "$expected_services" ]] || die "Unexpected Compose service set"

log "CHECK EXISTING NOVA INSTALLATION"
for service in db redis ingress api web gateway discovery mail; do
  id=$(container_id "$service")
  project=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$id")
  configured_service=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}}' "$id")
  [[ "$project" == nova-ai && "$configured_service" == "$service" ]] || die "Container ownership mismatch for $service"
done

db_id=$(container_id db)
redis_id=$(container_id redis)
ingress_id=$(container_id ingress)
caddy_id=$(docker inspect --format '{{.Id}}' caddy)
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$db_id")" == healthy ]] || die "PostgreSQL is not healthy"
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$redis_id")" == healthy ]] || die "Redis is not healthy"
[[ "$(docker inspect --format '{{.State.Running}}' "$ingress_id")" == true ]] || die "NOVA ingress is not running"
[[ "$(docker inspect --format '{{.State.Running}}' caddy)" == true ]] || die "Existing Caddy is not running"
[[ "$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Type}}:{{.Name}}{{end}}{{end}}' "$db_id")" == "volume:nova-ai_pgdata" ]] || die "Unexpected PostgreSQL data volume"

previous_tag=$(sed -n 's/^NOVA_IMAGE_TAG=//p' "$ENV_FILE")
[[ "$previous_tag" == "$PREVIOUS_API_SHA" || "$previous_tag" == "$TARGET_SHA" ]] || die "Unexpected current image tag"
for spec in "api:$PREVIOUS_API_SHA" "web:$PREVIOUS_API_SHA" "gateway:$PREVIOUS_OLD_SHA" "discovery:$PREVIOUS_OLD_SHA" "mail:$PREVIOUS_OLD_SHA"; do
  service=${spec%%:*}
  allowed=${spec#*:}
  revision=$(service_revision "$service")
  [[ "$revision" == "$allowed" || "$revision" == "$TARGET_SHA" ]] || die "Unexpected current revision for $service: $revision"
done

db_revision=$(docker exec "$db_id" psql -U nova -d nova -Atc 'SELECT version_num FROM alembic_version')
case "$db_revision" in
  0005|0006|0007) ;;
  *) die "Unexpected database revision: $db_revision" ;;
esac

log "DECRYPT AND VERIFY THE FRESH BACKUP"
VERIFY_DIR=$(mktemp -d /run/nova-ai-backup-verify.XXXXXX)
chmod 0700 "$VERIFY_DIR"
echo "Enter the GPG passphrase for the fresh backup. It will not be logged."
IFS= read -r -s -p "Backup passphrase: " BACKUP_PASSPHRASE </dev/tty
printf '\n' >/dev/tty
printf '%s\n' "$BACKUP_PASSPHRASE" | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 --decrypt --output "$VERIFY_DIR/backup.tar.gz" "$BACKUP_FILE"
unset BACKUP_PASSPHRASE
tar -tzf "$VERIFY_DIR/backup.tar.gz" > "$VERIFY_DIR/archive.list"
for member in nova.dump globals.sql nova-ai.env compose.yaml compose.production.yaml update-env-values.py backup-existing.sh upgrade-existing.sh rollback-existing.sh metadata.txt; do
  grep -Fx "$member" "$VERIFY_DIR/archive.list" >/dev/null || die "Required backup member is missing: $member"
done
mkdir "$VERIFY_DIR/extracted"
tar --no-same-owner --no-same-permissions -xzf "$VERIFY_DIR/backup.tar.gz" -C "$VERIFY_DIR/extracted"
grep -Fx "DATABASE_REVISION=$db_revision" "$VERIFY_DIR/extracted/metadata.txt" >/dev/null || die "Backup database revision differs from live database"
cmp -s "$VERIFY_DIR/extracted/nova-ai.env" "$ENV_FILE" || die "Production environment changed after backup"
cmp -s "$VERIFY_DIR/extracted/compose.yaml" "$REPO_DIR/compose.yaml" || die "Backup Compose configuration mismatch"
cmp -s "$VERIFY_DIR/extracted/compose.production.yaml" "$REPO_DIR/compose.production.yaml" || die "Backup production Compose mismatch"
cmp -s "$VERIFY_DIR/extracted/update-env-values.py" "$REPO_DIR/infrastructure/docker/update-env-values.py" || die "Backup dotenv helper mismatch"
docker exec -i "$db_id" pg_restore --list < "$VERIFY_DIR/extracted/nova.dump" > /dev/null
rm -rf -- "$VERIFY_DIR"
VERIFY_DIR=

root_free=$(df -Pk / | awk 'NR==2 {print $4}')
docker_root=$(docker info --format '{{.DockerRootDir}}')
docker_free=$(df -Pk "$docker_root" | awk 'NR==2 {print $4}')
mem_available=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
(( root_free >= 10*1024*1024 && docker_free >= 10*1024*1024 )) || die "Less than 10 GiB free on root or Docker storage"
(( mem_available >= 3*1024*1024 )) || die "Less than 3 GiB available memory"
echo "Database revision: $db_revision"
echo "Root/Docker free space: $(df -h / "$docker_root" | tail -n +2)"
echo "Available memory: $((mem_available / 1024)) MiB"
docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}' "$db_id" "$redis_id" "$ingress_id"

log "SAVE EXACT PRE-UPGRADE STATE"
install -d -o root -g root -m 0700 "$STATE_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
STATE_FILE=$(mktemp --suffix=.env "$STATE_DIR/$stamp.XXXXXX")
api_image=$(service_image api)
web_image=$(service_image web)
gateway_image=$(service_image gateway)
discovery_image=$(service_image discovery)
mail_image=$(service_image mail)
migrate_image=$("${compose[@]}" config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["migrate"]["image"])')
{
  printf 'PREVIOUS_TAG=%s\n' "$previous_tag"
  printf 'PREVIOUS_DB_REVISION=%s\n' "$db_revision"
  printf 'API_IMAGE=%s\n' "$api_image"
  printf 'WEB_IMAGE=%s\n' "$web_image"
  printf 'GATEWAY_IMAGE=%s\n' "$gateway_image"
  printf 'DISCOVERY_IMAGE=%s\n' "$discovery_image"
  printf 'MAIL_IMAGE=%s\n' "$mail_image"
  printf 'MIGRATE_IMAGE=%s\n' "$migrate_image"
  printf 'DB_CONTAINER_ID=%s\n' "$db_id"
  printf 'REDIS_CONTAINER_ID=%s\n' "$redis_id"
  printf 'INGRESS_CONTAINER_ID=%s\n' "$ingress_id"
  printf 'CADDY_CONTAINER_ID=%s\n' "$caddy_id"
  printf 'BACKUP_SHA=%s\n' "$BACKUP_SHA"
  printf 'TARGET_SHA=%s\n' "$TARGET_SHA"
  printf 'STATUS=prepared\n'
} > "$STATE_FILE"
chown root:root "$STATE_FILE"
chmod 0600 "$STATE_FILE"
echo "Rollback state: $STATE_FILE"

log "VERIFY GITHUB AND PRIVATE GHCR ACCESS"
login=$(sudo -u ubuntu -H gh api user --jq .login)
[[ "$login" == MohammedEmad333 ]] || die "ubuntu GH CLI is not authenticated as MohammedEmad333"
for package in api gateway web; do
  visibility=$(sudo -u ubuntu -H gh api "users/MohammedEmad333/packages/container/nova-ai-$package" --jq .visibility)
  [[ "$visibility" == private ]] || die "GHCR package is not private or cannot be verified: $package"
done

DOCKER_CONFIG_DIR=$(mktemp -d /run/nova-ai-docker.XXXXXX)
chmod 0700 "$DOCKER_CONFIG_DIR"
trap 'rc=$?; echo "FAILED at line $LINENO (exit $rc). No database downgrade or global Docker action was run. Inspect NOVA only. Rollback state: ${STATE_FILE:-not-created}" >&2; exit "$rc"' ERR

sudo -u ubuntu -H gh auth token --hostname github.com |
  DOCKER_CONFIG="$DOCKER_CONFIG_DIR" docker login ghcr.io --username MohammedEmad333 --password-stdin

log "PULL ONLY APPROVED NOVA APPLICATION IMAGES"
DOCKER_CONFIG="$DOCKER_CONFIG_DIR" NOVA_IMAGE_TAG="$TARGET_SHA" NOVA_API_IMAGE_TAG="$TARGET_SHA" NOVA_MIGRATE_IMAGE_TAG="$TARGET_SHA" NOVA_DISCOVERY_IMAGE_TAG="$TARGET_SHA" NOVA_MAIL_IMAGE_TAG="$TARGET_SHA" NOVA_GATEWAY_IMAGE_TAG="$TARGET_SHA" NOVA_WEB_IMAGE_TAG="$TARGET_SHA" "${compose[@]}" pull migrate gateway api discovery mail web

check_image ghcr.io/mohammedemad333/nova-ai-api "$API_DIGEST"
check_image ghcr.io/mohammedemad333/nova-ai-gateway "$GATEWAY_DIGEST"
check_image ghcr.io/mohammedemad333/nova-ai-web "$WEB_DIGEST"

env NOVA_IMAGE_TAG="$TARGET_SHA" NOVA_API_IMAGE_TAG="$TARGET_SHA" NOVA_MIGRATE_IMAGE_TAG="$TARGET_SHA" NOVA_DISCOVERY_IMAGE_TAG="$TARGET_SHA" NOVA_MAIL_IMAGE_TAG="$TARGET_SHA" NOVA_GATEWAY_IMAGE_TAG="$TARGET_SHA" NOVA_WEB_IMAGE_TAG="$TARGET_SHA" "${compose[@]}" config -q

log "APPLY ADDITIVE DATABASE MIGRATIONS"
db_revision=$(docker exec "$db_id" psql -U nova -d nova -Atc 'SELECT version_num FROM alembic_version')
if [[ "$db_revision" != 0007 ]]; then
  env DOCKER_CONFIG="$DOCKER_CONFIG_DIR" NOVA_IMAGE_TAG="$TARGET_SHA" NOVA_MIGRATE_IMAGE_TAG="$TARGET_SHA" "${compose[@]}" run --rm --no-deps --pull never migrate alembic upgrade head
fi
db_revision=$(docker exec "$db_id" psql -U nova -d nova -Atc 'SELECT version_num FROM alembic_version')
[[ "$db_revision" == 0007 ]] || die "Database migration did not reach 0007"
[[ "$(docker exec "$db_id" psql -U nova -d nova -Atc "SELECT count(*) FROM providers WHERE id='zai'")" == 1 ]] || die "Z.ai provider registration missing"
columns=$(docker exec "$db_id" psql -U nova -d nova -Atc "SELECT table_name || '.' || column_name FROM information_schema.columns WHERE table_schema='public' AND ((table_name='credentials' AND column_name='free_tier_confirmed') OR (table_name='messages' AND column_name IN ('provider','model'))) ORDER BY 1")
[[ "$(docker exec "$db_id" psql -U nova -d nova -Atc "SELECT COALESCE(has_table_privilege('nova_runtime', to_regclass('public.google_cloud_links'), 'SELECT,INSERT,UPDATE,DELETE'), false)")" == t ]] || die "Google link migration or runtime grants missing"
expected_columns=$(printf '%s\n' credentials.free_tier_confirmed messages.model messages.provider)
[[ "$columns" == "$expected_columns" ]] || die "Expected migration columns are missing"

log "PIN THE APPROVED RELEASE IN THE PROTECTED ENV FILE"
set_image_tags "$TARGET_SHA"
"${compose[@]}" config -q

log "UPDATE ONLY NOVA APPLICATION SERVICES"
DOCKER_CONFIG="$DOCKER_CONFIG_DIR" "${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 gateway
DOCKER_CONFIG="$DOCKER_CONFIG_DIR" "${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 discovery
DOCKER_CONFIG="$DOCKER_CONFIG_DIR" "${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 api
DOCKER_CONFIG="$DOCKER_CONFIG_DIR" "${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 mail
DOCKER_CONFIG="$DOCKER_CONFIG_DIR" "${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 180 web

log "VERIFY PROTECTED SERVICES WERE NOT RECREATED"
assert_same_container nova-ai-db-1 "$db_id"
assert_same_container nova-ai-redis-1 "$redis_id"
assert_same_container nova-ai-ingress-1 "$ingress_id"
assert_same_container caddy "$caddy_id"

for service in api discovery mail gateway web; do
  revision=$(service_revision "$service")
  [[ "$revision" == "$TARGET_SHA" ]] || die "Unexpected deployed revision for $service: $revision"
done
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$(container_id gateway)")" == healthy ]] || die "Gateway is not healthy"
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$(container_id api)")" == healthy ]] || die "API is not healthy"
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$(container_id web)")" == healthy ]] || die "Web is not healthy"
[[ "$(docker exec "$db_id" psql -U nova -d nova -Atc 'SELECT version_num FROM alembic_version')" == 0007 ]] || die "Database revision changed unexpectedly"
curl --fail --silent --show-error http://127.0.0.1:8201/api/health/ready >/dev/null
curl --fail --silent --show-error --output /dev/null http://127.0.0.1:8200/

printf '\nSTATUS=completed\n' >> "$STATE_FILE"
log "NOVA AI UPGRADE COMPLETE"
"${compose[@]}" ps
docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}' "$(container_id api)" "$(container_id web)" "$(container_id gateway)"
echo "APP_RELEASE=$TARGET_SHA"
echo "DATABASE_REVISION=0007"
echo "ROLLBACK_STATE=$STATE_FILE"
echo "No database volume, Redis, ingress, Caddy or unrelated Compose project was modified."
