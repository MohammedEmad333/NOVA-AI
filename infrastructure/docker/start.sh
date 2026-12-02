#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash infrastructure/docker/start.sh"
  exit 1
fi

env_file=/etc/nova-ai/.env
[[ -r "$env_file" ]] || { echo "Missing protected environment file: $env_file"; exit 1; }
tag=$(awk -F= '$1 == "NOVA_IMAGE_TAG" {print $2; exit}' "$env_file")
[[ "$tag" =~ ^[0-9a-f]{40}$ ]] || {
  echo "NOVA_IMAGE_TAG must be the exact 40-character image commit SHA."
  exit 1
}

if [[ "${NOVA_PRODUCTION_APPROVED:-}" != "1" ]]; then
  read -r -p 'Type DEPLOY NOVA-AI to start the production stack: ' answer
  [[ "$answer" == "DEPLOY NOVA-AI" ]] || { echo "Cancelled."; exit 1; }
fi

bash infrastructure/docker/preflight.sh
compose=(docker compose -p nova-ai --env-file "$env_file" -f compose.yaml -f compose.production.yaml)
"${compose[@]}" config -q
"${compose[@]}" pull
"${compose[@]}" up -d --no-build --wait --wait-timeout 300
"${compose[@]}" ps

curl --fail --silent --show-error http://127.0.0.1:8201/api/health/ready
curl --fail --silent --show-error --output /dev/null http://127.0.0.1:8200/
docker stats --no-stream $(docker compose -p nova-ai --env-file "$env_file" -f compose.yaml -f compose.production.yaml ps -q)
