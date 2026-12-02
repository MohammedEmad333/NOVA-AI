#!/usr/bin/env bash
# Generate first-run production secrets without printing them.
set -euo pipefail
umask 077

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo bash infrastructure/docker/production-env.sh"
  exit 1
fi

dir=/etc/nova-ai
file="$dir/.env"
install -d -o root -g root -m 0700 "$dir"
if [[ -e "$file" ]]; then
  echo "Refusing to overwrite existing production secrets: $file"
  exit 1
fi

tmp=$(mktemp "$dir/.env.XXXXXX")
trap 'rm -f "$tmp"' EXIT
{
  printf '# NOVA AI production environment. Root-owned, mode 0600. Never commit or print.\n'
  printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)"
  printf 'NOVA_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)"
  printf 'NOVA_MASTER_KEY=%s\n' "$(openssl rand -base64 32 | tr -d '\n')"
  printf 'GATEWAY_TOKEN=sk-%s\n' "$(openssl rand -hex 32)"
  printf 'NOVA_IMAGE_TAG=WAITING_FOR_GITHUB_IMAGE_BUILD\n'
  printf 'PUBLIC_ORIGIN=https://nova-ai.edubridge.win\n'
  printf 'REGISTRATION_OPEN=0\n'
  printf 'SMTP_HOST=\n'
  printf 'SMTP_USER=\n'
  printf 'SMTP_PASSWORD=\n'
  printf 'MAIL_FROM=\n'
} > "$tmp"
chown root:root "$tmp"
chmod 0600 "$tmp"
mv "$tmp" "$file"
trap - EXIT

echo "Created $file (root:root, mode 0600). Secret values were not displayed."
echo "Set NOVA_IMAGE_TAG to the exact 40-character main commit SHA after the image workflow succeeds."
echo "Public registration remains disabled by default."
