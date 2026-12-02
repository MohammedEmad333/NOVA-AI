#!/usr/bin/env bash
# Fresh, read-only production preflight. Does not pull images or change host state.
set -euo pipefail

[[ "${EUID}" -eq 0 ]] || { echo "Run as root: sudo bash infrastructure/docker/preflight.sh"; exit 1; }
[[ "$(uname -m)" == aarch64 ]] || { echo "Expected ARM64 host"; exit 1; }

docker compose version
docker info --format 'Docker {{.ServerVersion}} | {{.NCPU}} CPUs | {{.ContainersRunning}} running containers'

root=$(docker info --format '{{.DockerRootDir}}')
for directory in / "$root"; do
  free=$(df -Pk "$directory" | awk 'NR==2 {print $4}')
  (( free >= 16*1024*1024 )) || { echo "STOP: less than 16 GiB available on $directory"; exit 1; }
done

mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
(( mem >= 4*1024*1024 )) || { echo "STOP: less than 4 GiB available memory"; exit 1; }

listeners=$(ss -H -ltn '( sport = :8200 or sport = :8201 )')
[[ -z "$listeners" ]] || { echo "STOP: a NOVA production port is already occupied"; exit 1; }

[[ -r /home/ubuntu/caddy/Caddyfile ]] || { echo "STOP: Caddyfile is unavailable"; exit 1; }
caddy_mode=$(docker inspect caddy --format '{{.HostConfig.NetworkMode}}')
[[ "$caddy_mode" == "host" ]] || { echo "STOP: expected existing Caddy host networking"; exit 1; }
if grep -Fq 'nova-ai.edubridge.win' /home/ubuntu/caddy/Caddyfile; then
  echo "STOP: NOVA hostname already appears in Caddyfile; review ownership first."
  exit 1
fi

if docker ps -aq --filter label=com.docker.compose.project=nova-ai | grep -q .; then
  echo "STOP: a NOVA Compose project already exists; inspect it before first deployment."
  exit 1
fi

if docker network ls --format '{{.Name}}' | grep -Eq '^nova-ai_(data|gateway|egress|edge|web)$'; then
  echo "STOP: a NOVA network already exists; inspect it before first deployment."
  exit 1
fi

if [[ -r /proc/pressure/cpu ]]; then
  some=$(awk '$1=="some" {for(i=2;i<=NF;i++) if($i ~ /^avg10=/){sub(/^avg10=/,"",$i);print $i;exit}}' /proc/pressure/cpu)
  full=$(awk '$1=="full" {for(i=2;i<=NF;i++) if($i ~ /^avg10=/){sub(/^avg10=/,"",$i);print $i;exit}}' /proc/pressure/cpu)
  echo "CPU PSI avg10: some=${some:-unknown}% full=${full:-unknown}%"
  if [[ -n "$some" ]] && awk -v value="$some" 'BEGIN {exit !(value > 25)}'; then
    echo "STOP: CPU contention is above the 25% preflight threshold."
    exit 1
  fi
  if [[ -n "$full" ]] && awk -v value="$full" 'BEGIN {exit !(value > 1)}'; then
    echo "STOP: full CPU pressure is above the 1% preflight threshold."
    exit 1
  fi
fi

echo "===== CURRENT CONTAINER LOAD ====="
docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}'
echo "===== DISK ====="
df -h / "$root"
echo "Read-only production preflight passed. No Caddy or DNS changes were made."
