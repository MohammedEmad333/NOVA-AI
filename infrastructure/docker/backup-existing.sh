#!/usr/bin/env bash
# Create a fresh encrypted backup of the existing NOVA production database and recovery configuration.
set -Eeuo pipefail
umask 077

DB_CONTAINER=nova-ai-db-1
ENV_FILE=/etc/nova-ai/.env
REPO_DIR=/home/ubuntu/NOVA-AI
BACKUP_DIR=/home/ubuntu/nova-ai-backups

die() { echo "STOP: $*" >&2; exit 1; }

[[ "$EUID" -eq 0 ]] || die "Run with sudo: sudo bash infrastructure/docker/backup-existing.sh"
[[ "$(uname -m)" == aarch64 ]] || die "Expected ARM64 production host"
[[ -r "$ENV_FILE" ]] || die "Protected NOVA environment file is missing"
[[ "$(stat -c '%U:%G:%a' "$ENV_FILE")" == "root:root:600" ]] || die "Environment file must be root:root mode 0600"
[[ -d "$REPO_DIR/.git" ]] || die "NOVA repository checkout is missing"
origin=$(sudo -u ubuntu -H git -C "$REPO_DIR" remote get-url origin)
[[ "$origin" == "https://github.com/MohammedEmad333/NOVA-AI.git" || "$origin" == "git@github.com:MohammedEmad333/NOVA-AI.git" ]] || die "Unexpected Git origin"
[[ "$(sudo -u ubuntu -H git -C "$REPO_DIR" branch --show-current)" == main ]] || die "Checkout main before creating the upgrade backup"
[[ -z "$(sudo -u ubuntu -H git -C "$REPO_DIR" status --porcelain)" ]] || die "Repository working tree is not clean"
sudo -u ubuntu -H git -C "$REPO_DIR" fetch --quiet origin main
[[ "$(sudo -u ubuntu -H git -C "$REPO_DIR" rev-parse HEAD)" == "$(sudo -u ubuntu -H git -C "$REPO_DIR" rev-parse origin/main)" ]] || die "Checkout is not the latest origin/main"
[[ "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$DB_CONTAINER")" == nova-ai ]] || die "Database container is not owned by NOVA"
[[ "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}}' "$DB_CONTAINER")" == db ]] || die "Unexpected database service"
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$DB_CONTAINER")" == healthy ]] || die "PostgreSQL is not healthy"
[[ "$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Type}}:{{.Name}}{{end}}{{end}}' "$DB_CONTAINER")" == "volume:nova-ai_pgdata" ]] || die "Unexpected PostgreSQL data volume"

revision=$(docker exec "$DB_CONTAINER" psql -U nova -d nova -Atc 'SELECT version_num FROM alembic_version')
case "$revision" in
  0003|0004|0005|0006|0007) ;;
  *) die "Unexpected database migration revision: $revision" ;;
esac

db_bytes=$(docker exec "$DB_CONTAINER" psql -U nova -d nova -Atc "SELECT pg_database_size('nova')")
install -d -o ubuntu -g ubuntu -m 0700 "$BACKUP_DIR"
available=$(df -B1 --output=avail "$BACKUP_DIR" | tail -1 | tr -d ' ')
required=$((db_bytes * 2 + 1073741824))
(( available >= required )) || die "Insufficient free space for a verified backup"

work=$(mktemp -d /var/tmp/nova-ai-backup.XXXXXX)
chmod 0700 "$work"
passphrase=
verify_passphrase=
output=
backup_success=0
cleanup() {
  rm -rf -- "$work"
  if [[ "$backup_success" != 1 && -n "$output" ]]; then
    rm -f -- "$output"
  fi
  unset passphrase verify_passphrase 2>/dev/null || true
}
trap cleanup EXIT

echo "===== NOVA DATABASE BACKUP ====="
echo "--- Export database ---"
docker exec "$DB_CONTAINER" pg_dump -U nova -d nova -Fc > "$work/nova.dump"
test -s "$work/nova.dump"

echo "--- Export PostgreSQL roles and grants ---"
docker exec "$DB_CONTAINER" pg_dumpall -U nova --globals-only > "$work/globals.sql"
test -s "$work/globals.sql"

echo "--- Validate PostgreSQL dump ---"
docker exec -i "$DB_CONTAINER" pg_restore --list < "$work/nova.dump" > /dev/null

echo "--- Capture protected recovery configuration ---"
install -m 0600 "$ENV_FILE" "$work/nova-ai.env"
install -m 0600 "$REPO_DIR/compose.yaml" "$work/compose.yaml"
install -m 0600 "$REPO_DIR/compose.production.yaml" "$work/compose.production.yaml"
install -m 0600 "$REPO_DIR/infrastructure/docker/update-env-values.py" "$work/update-env-values.py"
install -m 0600 "$REPO_DIR/infrastructure/docker/backup-existing.sh" "$work/backup-existing.sh"
install -m 0600 "$REPO_DIR/infrastructure/docker/upgrade-existing.sh" "$work/upgrade-existing.sh"
install -m 0600 "$REPO_DIR/infrastructure/docker/rollback-existing.sh" "$work/rollback-existing.sh"
{
  printf 'CREATED_UTC=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'REPOSITORY_REVISION=%s\n' "$(sudo -u ubuntu -H git -C "$REPO_DIR" rev-parse HEAD)"
  printf 'DATABASE_REVISION=%s\n' "$revision"
  printf 'DATABASE_BYTES=%s\n' "$db_bytes"
  printf 'NOVA_IMAGE_TAG=%s\n' "$(sed -n 's/^NOVA_IMAGE_TAG=//p' "$ENV_FILE")"
  for name in nova-ai-api-1 nova-ai-web-1 nova-ai-gateway-1 nova-ai-discovery-1 nova-ai-mail-1; do
    docker inspect --format '{{.Name}} {{.Config.Image}} {{.Image}}' "$name"
  done
} > "$work/metadata.txt"
chmod 0600 "$work/metadata.txt"

tar -czf "$work/backup.tar.gz" -C "$work" nova.dump globals.sql nova-ai.env compose.yaml compose.production.yaml update-env-values.py backup-existing.sh upgrade-existing.sh rollback-existing.sh metadata.txt
test -s "$work/backup.tar.gz"

stamp=$(date -u +%Y%m%dT%H%M%SZ)
output="$BACKUP_DIR/nova-ai-pre-upgrade-$stamp.tar.gz.gpg"

echo
echo "Enter a new strong GPG passphrase (at least 20 characters)."
echo "Save it in Bitwarden. Do not send it to ChatGPT."
IFS= read -r -s -p "Backup passphrase: " passphrase </dev/tty
printf '\n' >/dev/tty
[[ "${#passphrase}" -ge 20 ]] || die "Passphrase must contain at least 20 characters"

printf '%s\n' "$passphrase" | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 --symmetric --cipher-algo AES256 --output "$output" "$work/backup.tar.gz"
chmod 0600 "$output"

echo "--- Decrypt and validate encrypted archive ---"
IFS= read -r -s -p "Re-enter passphrase: " verify_passphrase </dev/tty
printf '\n' >/dev/tty
[[ "$passphrase" == "$verify_passphrase" ]] || die "Passphrases do not match"

printf '%s\n' "$verify_passphrase" | gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 --decrypt --output "$work/verified.tar.gz" "$output"
mkdir "$work/verified"
tar -xzf "$work/verified.tar.gz" -C "$work/verified"
docker exec -i "$DB_CONTAINER" pg_restore --list < "$work/verified/nova.dump" > /dev/null
test -s "$work/verified/globals.sql"
test -s "$work/verified/nova-ai.env"
test -s "$work/verified/compose.yaml"
test -s "$work/verified/compose.production.yaml"
test -s "$work/verified/update-env-values.py"
test -s "$work/verified/backup-existing.sh"
test -s "$work/verified/upgrade-existing.sh"
test -s "$work/verified/rollback-existing.sh"

chown ubuntu:ubuntu "$output"
chmod 0600 "$output"

echo
echo "===== BACKUP SUCCESS ====="
echo "BACKUP_FILE=$output"
echo "BACKUP_SHA256:"
sha256sum "$output"
backup_success=1
echo "BACKUP_VERIFY=PASS"
echo "DATABASE_REVISION=$revision"
echo "The backup includes database data, PostgreSQL globals, protected env, and Compose configuration."
