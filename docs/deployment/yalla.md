# Yalla deployment preparation

Deployment approval is outstanding. The supplied historical inventory described Ubuntu 22.04.5 ARM64, two cores, 11 GiB RAM, 34 GB free root storage and 32 running containers. These values cannot authorize startup. Obtain a new read-only session and inspect host conditions at deployment time.

1. From a dedicated NOVA checkout run `bash infrastructure/docker/preflight.sh`. Review CPU/memory pressure, Docker filesystem free space, network names, live listeners and resource use. Confirm ports 8200/8201 are free, Caddy is in host network mode, review the full site/import configuration locally, check for hostname conflicts and confirm that existing workloads have headroom. The script requires 4 GiB available memory and 16 GiB free on root and Docker storage. Larger build needs can exceed these thresholds.
2. Verify every base image has a linux/arm64 manifest. Build and smoke-test the reviewed commit on an isolated ARM64 runner, including migration, real HTTP calls, process health and load. Transfer reviewed images to the NOVA project by digest or use docker save/load from the isolated build. Recheck resources after loading. Stop if the stack cannot fit. Keep build jobs off Yalla. Use a separate host or move the gateway to a dedicated instance if measurements exceed budget.
3. Stage secrets in a new owner-only .env file on the host. Use a secret manager and separate encrypted backups. Set POSTGRES_PASSWORD (migration owner) and NOVA_DB_PASSWORD (unprivileged runtime login) to separate high-entropy URL-safe hex strings. The initialization script provisions the runtime login on the first empty NOVA volume. NOVA_MASTER_KEY is 32 random bytes in base64. GATEWAY_TOKEN is a random sk-prefixed internal service token. PUBLIC_ORIGIN is https://nova-ai.edubridge.win. DATABASE_URL and REDIS_URL are assembled by Compose. SMTP_HOST, SMTP_USER, SMTP_PASSWORD or SMTP_PASSWORD_FILE and MAIL_FROM are optional for the operator mail command.
4. Validate Compose without printing resolved secrets. After explicit approval to launch only this dedicated stack, use the following commands from the reviewed checkout. Build commands run on the separate ARM64 builder. The launch wrapper on Yalla expects images already present. After a partial startup, inspect only this project; re-running initial preflight after ports are bound deliberately requires an operator to review ownership.

```sh
# Isolated ARM64 builder, with disposable validation values
docker compose -p nova-ai config -q
docker compose -p nova-ai build --pull
# Yalla after approved image transfer, config review and launch approval
bash infrastructure/docker/start.sh
docker compose -p nova-ai ps
curl --fail http://127.0.0.1:8201/api/health/ready
curl --fail --output /dev/null http://127.0.0.1:8200/
docker stats --no-stream $(docker compose -p nova-ai ps -q)
```

Including ingress (48 MiB), discovery (128 MiB) and mail (160 MiB), the steady-state memory ceilings total 2640 MiB (API 512, web 384, gateway 768, PostgreSQL 512, Redis 128). The capacity check has a separate 64 MiB ceiling and the one-shot migration 192 MiB. Budget extra for Docker, network, kernel buffers, images, temporary data and backups. On-disk data growth is not capped. The capacity check precedes dependency startup and automatic container restarts are disabled.

## Caddy and DNS

The proposed isolated site block is infrastructure/caddy/nova-ai.caddy. It preserves the /api prefix and gives all other routes to Next.js. Generate a proposed diff from a private copy of the live configuration. Use the site's current Caddy version, modules, environment and imports to validate the assembled configuration in an isolated matching context. Review imports relative to their original directory. Do not display the existing file or secret-bearing context in chat. The zero-context diff below contains only the added site block. Stop if any existing line would change.

```sh
umask 077
candidate=$(mktemp)
cat /home/ubuntu/caddy/Caddyfile > "$candidate"
printf '\n' >> "$candidate"
cat infrastructure/caddy/nova-ai.caddy >> "$candidate"
diff -U0 /home/ubuntu/caddy/Caddyfile "$candidate"
# In a matching validation context with access to existing imports and certificates
caddy validate --config "$candidate" --adapter caddyfile
```

A diff exit code of 1 indicates differences. Present the exact diff and successful validation, then obtain explicit approval before applying it or reloading Caddy. Unrelated sites and containers are outside this deployment. If DNS is missing, the proposed Cloudflare record in zone edubridge.win is type A, name nova-ai, value equal to the owner's confirmed public ingress IPv4 address, TTL Auto. Confirm the desired proxy mode with the owner. Add AAAA only for a verified IPv6 ingress. DNS changes require separate authorization.


## Product preparation for revision 0002

Apply migrations in the isolated builder/staging stack and verify the API readiness response. The app runtime and migration-owner accounts must be separate. The API has no external Docker network. Host Caddy continues routing the localhost API port, now served by the NOVA ingress container. No Caddy change is needed for the upgrade from the foundation block. The ingress disables response buffering. Confirm first-byte and cancellation behavior through the actual staging reverse proxy.

Leave REGISTRATION_OPEN=0 until SMTP_HOST, SMTP_USER, SMTP_PASSWORD and MAIL_FROM are configured for the mail worker and a real mailbox round trip passes in staging. Use REGISTRATION_OPEN=1 only in the controlled environment for that test. Complete the first-administrator command, enable a candidate provider, add a personal staging credential, discover candidate models, explicitly verify one model and send a streamed chat from both clients. Document live evidence separately from synthetic CI results. Public registration and production launch require owner approval.
