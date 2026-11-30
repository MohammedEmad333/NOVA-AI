#!/usr/bin/env bash
# Fresh, read-only host checks. No environment or container inspection dumps.
set -euo pipefail
[[ "$(uname -m)" == aarch64 ]] || { echo "Expected ARM64 host"; exit 1; }
docker compose version
docker info --format 'Docker {{.ServerVersion}} | {{.NCPU}} CPUs | {{.ContainersRunning}} running containers'
root=$(docker info --format '{{.DockerRootDir}}')
for directory in / "$root"; do
  free=$(df -Pk "$directory" | awk 'NR==2 {print $4}')
  (( free >= 16*1024*1024 )) || { echo "Less than 16 GiB available"; exit 1; }
done
mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
(( mem >= 4*1024*1024 )) || { echo "Less than 4 GiB available memory"; exit 1; }
listeners=$(ss -H -ltn '( sport = :8200 or sport = :8201 )')
[[ -z "$listeners" ]] || { echo "A proposed port is occupied"; exit 1; }
[[ -r /home/ubuntu/caddy/Caddyfile ]]
if grep -Fq 'nova-ai.edubridge.win' /home/ubuntu/caddy/Caddyfile; then
  echo "Hostname already present; review existing ownership"; exit 1
fi
docker network ls --format '{{.Name}}'
docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}'
echo "Review imported Caddy files locally, host network mode, DNS, ARM64 image manifests and existing load before approval."
