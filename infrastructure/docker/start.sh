#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
bash infrastructure/docker/preflight.sh
docker compose -p nova-ai config -q
docker compose -p nova-ai up -d --no-build --wait
