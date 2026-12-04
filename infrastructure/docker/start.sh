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
[[ "$tag" == "18d747b26b8f3482635c6812d196a6c6fce96cf1" ]] || {
  echo "STOP: this reviewed startup script is pinned to the currently approved release."
  exit 1
}

if [[ "${NOVA_PRODUCTION_APPROVED:-}" != "1" ]]; then
  read -r -p 'Type DEPLOY NOVA-AI to start the production stack: ' answer
  [[ "$answer" == "DEPLOY NOVA-AI" ]] || { echo "Cancelled."; exit 1; }
fi

bash infrastructure/docker/preflight.sh
compose=(docker compose -p nova-ai --env-file "$env_file" -f compose.yaml -f compose.production.yaml)
"${compose[@]}" config -q

# sudo Docker normally reads /root/.docker/config.json, not ubuntu's GH CLI
# credential. Use a root-only temporary Docker config and stream the existing
# ubuntu GH CLI token through stdin. Never print it or place it in argv/history.
tmp=$(mktemp -d /run/nova-ai-docker.XXXXXX)
chmod 0700 "$tmp"
cleanup() {
  docker --config "$tmp" logout ghcr.io >/dev/null 2>&1 || true
  rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

login=$(sudo -u ubuntu -H gh api --hostname github.com user --jq .login)
[[ "$login" == "MohammedEmad333" ]] || {
  echo "STOP: ubuntu GH CLI identity is not MohammedEmad333."
  exit 1
}

sudo -u ubuntu -H gh auth token --hostname github.com |
  DOCKER_CONFIG="$tmp" docker login ghcr.io --username MohammedEmad333 --password-stdin

DOCKER_CONFIG="$tmp" "${compose[@]}" pull
DOCKER_CONFIG="$tmp" "${compose[@]}" up -d --no-build --wait --wait-timeout 300
"${compose[@]}" ps

curl --fail --silent --show-error http://127.0.0.1:8201/api/health/ready
curl --fail --silent --show-error --output /dev/null http://127.0.0.1:8200/
docker stats --no-stream $(docker compose -p nova-ai --env-file "$env_file" -f compose.yaml -f compose.production.yaml ps -q)
