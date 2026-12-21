# NOVA AI direct production deployment on Yalla

## Release identity and constraints

- Repository: MohammedEmad333/NOVA-AI (public source; production images stay private).
- Production branch: main.
- Production hostname: nova-ai.edubridge.win.
- Compose project: nova-ai.
- Web ingress: 127.0.0.1:8200.
- API ingress: 127.0.0.1:8201.
- Images: private GHCR, immutable 40-character source commit tags, linux/arm64 only.
- AI inference: strict BYOK. No platform-owned or shared inference keys.
- Registration: REGISTRATION_OPEN=0 until owner, mail, provider and acceptance checks pass.

The host is shared production infrastructure. Never stop, recreate, reconfigure or prune unrelated services, networks, volumes or images. Do not build application images on Yalla. Do not expose database, Redis, gateway or application ports publicly.

## 1. Build immutable ARM64 images

After the production-release pull request is reviewed and merged, the Publish production images workflow runs on the main branch. It builds the API, LiteLLM gateway and Next.js Web images on a native ARM64 runner and pushes commit-SHA tags to GHCR. It also publishes SBOM/provenance metadata and reports image digests.

Verify all three images were published successfully and record the exact source commit SHA and digests from the workflow summary. Do not use latest or a floating tag. Image publishing does not deploy containers.

## 2. Fresh host preflight

Use a dedicated checkout of the exact reviewed main commit in /home/ubuntu/NOVA-AI. Before any image pull or container creation:

~~~sh
cd /home/ubuntu/NOVA-AI
sudo bash infrastructure/docker/preflight.sh
~~~

The read-only preflight requires ARM64, at least 4 GiB MemAvailable, at least 16 GiB free on both root and Docker storage, free localhost ports 8200/8201, existing Caddy host networking, no existing NOVA Compose project/networks, and CPU pressure below its stop thresholds. Review the printed Docker usage, CPU PSI and disk output. If any check fails, stop. The previous inventory is historical and is not a substitute for this check.

## 3. Create protected production secrets

Only after the release commit and image build are verified:

~~~sh
cd /home/ubuntu/NOVA-AI
sudo bash infrastructure/docker/production-env.sh
~~~

This creates /etc/nova-ai/.env as root-owned mode 0600 and refuses to overwrite it. It generates separate high-entropy values for:
- POSTGRES_PASSWORD: migration-owner/database superuser password.
- NOVA_DB_PASSWORD: restricted application database login password.
- NOVA_MASTER_KEY: 32-byte base64 encryption master key.
- GATEWAY_TOKEN: internal API-to-gateway authentication token.

Never cat, print, paste, commit or send this file. Back up NOVA_MASTER_KEY separately in an approved encrypted recovery vault. Losing it makes stored provider credentials undecryptable. Database backups contain user email addresses, conversation text and encrypted provider keys; encrypt and transfer them off-host.

Edit the file locally with a protected editor. Set NOVA_IMAGE_TAG to the exact 40-character main commit SHA from the successful image workflow. Configure SMTP before enabling registration:
- SMTP_HOST: provider SMTP hostname.
- SMTP_USER: SMTP username.
- SMTP_PASSWORD: SMTP password.
- MAIL_FROM: verified sender address.

The current mail implementation uses SMTP over implicit TLS on port 465. Verify the selected mail provider supports this. If SMTP is not ready, keep registration closed.

## 4. Private GHCR image pull

The GHCR packages must remain private. Authenticate the Yalla host with an approved token with read:packages access to this repository's packages. Use an interactive login so the token is not in command history:

The production startup script runs as root and therefore cannot rely on the ubuntu user's default Docker credential store. It verifies the ubuntu GitHub CLI identity, streams that user's existing token to Docker login through stdin, and uses a temporary root-only Docker config under /run. The temporary config is removed on exit. Do not manually copy the token into root's Docker config.

~~~sh
gh auth status
gh api users/MohammedEmad333/packages/container/nova-ai-api --jq .visibility
gh api users/MohammedEmad333/packages/container/nova-ai-gateway --jq .visibility
gh api users/MohammedEmad333/packages/container/nova-ai-web --jq .visibility
~~~

The startup script performs the private registry login and pull itself after the explicit deployment confirmation. The token is never printed or placed in shell arguments/history.

Do not print or share the token. If gh auth refresh cannot grant package scope, use a separately issued read-only package token entered interactively; never put it in shell arguments or files committed to Git.

## 5. Validate production Compose without displaying secrets

~~~sh
cd /home/ubuntu/NOVA-AI
sudo docker compose -p nova-ai --env-file /etc/nova-ai/.env -f compose.yaml -f compose.production.yaml config -q
sudo docker compose -p nova-ai --env-file /etc/nova-ai/.env -f compose.yaml -f compose.production.yaml config --services
~~~

Review that only NOVA services are listed, application images use the exact SHA tag, build definitions have been removed by the production overlay, and only Web/API ingress publish localhost ports. Never paste resolved Compose output into chat because it can contain credentials.

## 5A. Approved immutable image release

The PR #7 release is pinned to main commit `18d747b26b8f3482635c6812d196a6c6fce96cf1`. The startup guard in `infrastructure/docker/start.sh` accepts this exact image tag only. The successful ARM64 publication run is [47401336901](https://github.com/MohammedEmad333/NOVA-AI/actions/runs/47401336901). Verified private GHCR image digests:

- API: `sha256:9b7006aa4defae41bcce156a741c13dc0689f46585253180621225e9cf44ca9c`
- Gateway: `sha256:6ac687a9c5904895f521fbbc076e82971a0c36bd5fbc33cfe7afc99bd16bb74a`
- Web: `sha256:d29b7e8f7c3783593a36fbbd9b4c2c9b142054366d0169582635c6812d196a6c6fce96cf1`

All three images were verified as `linux/arm64`, matched the release revision label, and were pulled by the publishing workflow. Do not replace these values with `latest` or a floating tag.

## 5B. Upgrade an existing production installation

Do not use the fresh-install `preflight.sh` or `start.sh` on a host that already runs the NOVA Compose project. The dedicated `infrastructure/docker/backup-existing.sh` and `upgrade-existing.sh` scripts are for the existing Yalla installation only.

Create a fresh encrypted backup immediately before the upgrade. The older pre-PR7 backup is retained for recovery but is not accepted by the upgrade script because it may not contain the latest production writes:

~~~sh
cd /home/ubuntu/NOVA-AI
sudo bash infrastructure/docker/backup-existing.sh
~~~

Download the resulting `.tar.gz.gpg` file off-host. Verify its SHA-256 on the device that holds the downloaded copy. Store the GPG passphrase in Bitwarden. Do not paste the passphrase or backup contents into chat. Keep the new backup on the server and the off-host copy until release acceptance is complete.

After the upgrade-script PR is reviewed and merged, update the server checkout without restarting containers:

~~~sh
cd /home/ubuntu/NOVA-AI
git status --short
git fetch origin main
git checkout main
git pull --ff-only origin main
~~~

Run the upgrade using the exact fresh backup path and SHA-256 printed by the backup script:

~~~sh
sudo env \
  NOVA_TARGET_SHA="$reviewed_main_sha" \
  NOVA_PREVIOUS_API_SHA="$verified_running_api_sha" \
  NOVA_PREVIOUS_AUX_SHA="$verified_running_aux_sha" \
  NOVA_API_DIGEST="$reviewed_api_digest" \
  NOVA_GATEWAY_DIGEST="$reviewed_gateway_digest" \
  NOVA_WEB_DIGEST="$reviewed_web_digest" \
  NOVA_BACKUP_FILE="$fresh_encrypted_backup" \
  NOVA_BACKUP_SHA256="$verified_backup_sha256" \
  bash infrastructure/docker/upgrade-existing.sh
~~~

The upgrade script rejects backups older than 24 hours, verifies the file checksum, decrypts the archive interactively, checks its database revision and live configuration, and inspects the PostgreSQL dump, and asks for an explicit confirmation that the downloaded off-host copy was checksum-verified. It validates the Compose project and service ownership, PostgreSQL volume, healthy database and Redis, available resources, current image revisions, private GHCR access, and exact ARM64 image digests for the owner-approved target SHA. Set the prior API/Web and auxiliary image revisions from live image labels. The auxiliary revision defaults to the API revision when all services run the same release.

The script uses an atomic dotenv helper to set all service image tags together. The helper is included in the encrypted recovery archive. The script records the previous per-service image references and protected container IDs under `/var/backups/nova-ai-upgrades/`, pulls only NOVA application images, applies additive migration 0006, then updates Gateway, Discovery, API, Mail and Web sequentially. It uses `--no-deps` and verifies PostgreSQL, Redis, NOVA ingress and host Caddy retain their original container IDs. It does not invoke fresh-install preflight, change DNS/Caddy, restart the database/cache/ingress, prune resources, or touch unrelated Compose projects.

Production Compose supports per-service image tags. This is required because the current installation has a mixed prior state (API/Web at one revision and Gateway/Discovery/Mail at another). The upgrade sets all service-specific tags to the approved release. The rollback restores each service's exact previous tag in the protected env file, so future Compose operations continue to resolve the same image set.

If application health fails after migration, use the state file emitted by the upgrade script:

~~~sh
sudo bash infrastructure/docker/rollback-existing.sh /var/backups/nova-ai-upgrades/<timestamp>.env
~~~

Rollback restores the exact previous per-service application image references and previous image tag. When 0006 is active, follow the separately approved recovery below before running the application rollback. Keep the rollback state file and encrypted backups until acceptance is complete.

## 6. First production startup

Startup is a production change. Confirm a current backup destination and recovery-key custody, review the exact commit, image digests, Compose service list, resource budget and host preflight. Then run the deployment script and type its confirmation when prompted:

~~~sh
cd /home/ubuntu/NOVA-AI
sudo bash infrastructure/docker/start.sh
~~~

The script validates the environment SHA, reruns read-only preflight, validates Compose, pulls immutable images and starts only Compose project nova-ai. It uses --no-build, waits for health checks, and checks Web/API readiness. Never run global Docker cleanup. Do not run docker compose down without the explicit NOVA project and both Compose files.

After startup:

~~~sh
sudo docker compose -p nova-ai --env-file /etc/nova-ai/.env -f compose.yaml -f compose.production.yaml ps
curl --fail http://127.0.0.1:8201/api/health/ready
curl --fail --output /dev/null http://127.0.0.1:8200/
sudo docker stats --no-stream $(sudo docker compose -p nova-ai --env-file /etc/nova-ai/.env -f compose.yaml -f compose.production.yaml ps -q)
~~~

The current resource ceilings total approximately 2.64 GiB across steady-state services, plus the short-lived 64 MiB capacity guard and 192 MiB migration job. This is a configured ceiling, not a measured load guarantee. The host has two CPU cores and unrelated workloads; if CPU PSI rises or services degrade, stop and reassess. Do not raise limits or alter other workloads to accommodate NOVA.

## 7. First administrator and private access

Public registration remains closed. The first administrator can be provisioned without public signup or email delivery by using the protected database-owner CLI. After Compose is healthy, use a verified owner-controlled email and enter the password only at the interactive prompt:

~~~sh
sudo docker compose -p nova-ai --env-file /etc/nova-ai/.env -f compose.yaml -f compose.production.yaml run --rm --no-deps migrate python -m nova.operator --create-first-admin owner@example.org
~~~

The command creates one verified operator and atomically consumes the permanent one-time bootstrap marker. It does not open registration. Keep database-owner access restricted. Do not put the initial password in command arguments or shell history.

The site is not publicly routed until the separate Caddy and DNS steps below are approved. For initial validation, use a private SSH tunnel to the Web port and a trusted HTTPS access method. Do not expose 8200/8201 publicly or disable certificate checks. Mobile must use a valid HTTPS origin.

## 8. Caddy and DNS are separate approved changes

The live Yalla host currently serves nova-ai.edubridge.win through a Cloudflare Tunnel (cloudflared service), not through Caddy. The NOVA ingress sets X-Forwarded-Host from Host itself, so the Google OAuth callback host check works on either path. After changing infrastructure/ingress/nginx.conf, recreate only the ingress (`up -d --no-deps --force-recreate ingress`): the file is a single-file bind mount, so a git pull alone leaves the container reading the old copy.

The proposed site block is infrastructure/caddy/nova-ai.caddy. It routes /api/* to 127.0.0.1:8201 and all other paths to 127.0.0.1:8200. Generate and inspect a zero-context diff against the live Caddyfile locally. Validate the complete candidate with the same Caddy version, modules, environment and import paths. The live file may contain other sites and must never be replaced.

~~~sh
umask 077
candidate=$(mktemp)
trap 'rm -f "$candidate"' EXIT
cat /home/ubuntu/caddy/Caddyfile > "$candidate"
printf '\n' >> "$candidate"
cat /home/ubuntu/NOVA-AI/infrastructure/caddy/nova-ai.caddy >> "$candidate"
diff -U0 /home/ubuntu/caddy/Caddyfile "$candidate"
~~~

Only after reviewing the exact diff and successful validation should the owner authorize applying the single new site block and reloading Caddy. No existing block may change.

Cloudflare DNS requires a separate owner-approved record: type A, name nova-ai, value the confirmed public ingress IPv4, TTL Auto. Confirm proxied versus DNS-only mode. Add AAAA only for a verified IPv6 ingress. Do not guess the public IP or change DNS automatically.

## 9. Production acceptance before public launch

Keep REGISTRATION_OPEN=0 until:
- Owner account is created and admin access is verified.
- SMTP delivers a real verification and recovery message, and both codes redeem correctly.
- At least one provider has been enabled by the administrator and tested with an authorized personal key entered directly in the HTTPS UI.
- A real streamed conversation succeeds and cancellation is verified.
- Web Arabic/English and responsive behavior are checked.
- Physical Android build uses the production HTTPS origin and successfully signs in and syncs history.
- Backup is created off-host, encrypted, and restore is rehearsed in a separate database; master-key recovery is verified.
- Resource usage and CPU pressure are observed under a controlled low-volume workload.
- No secrets appear in logs, client storage, URLs or responses.

Each provider needs its own live acceptance result. Mock CI tests are not live-provider verification. Provider calls may incur user charges. Public registration requires a separate explicit owner decision after these checks.

## 10. Rollback

Before migrations, record the previous image SHA and encrypted backup. If application startup fails, inspect only nova-ai containers and logs, redact sensitive values, and roll back the image tag to the previously recorded SHA only after confirming database compatibility. Migrations 0002 and 0003 are not automatically reversed as a deployment rollback. Do not downgrade production schema blindly. If database restore is required, restore to a separate database first and obtain a reviewed cutover plan.

## 11. Direct-production decision

The owner explicitly selected direct production on Yalla and rejected a separate staging deployment. No staging stack, staging hostname, or staging DNS record is part of this plan.

Before deployment, compare each image tag and digest with the publication run, confirm package visibility is private, and authenticate as the intended pull identity to verify access to all three digests. The publishing workflow authenticates as GitHub Actions.

### Free routing and existing installations

Schema 0006 is required by the new API. It adds encrypted Google links and a credential/owner integrity constraint. Existing OpenRouter grants retain their original expiry. Reverify OpenRouter pairs whose stored pricing is unknown.

Keep Google OAuth unconfigured until the owner accepts the provider policy and verifies the exact HTTPS OAuth callback. For an approved Google rollout, add the OAuth configuration to the protected environment before creating the verified off-host backup. Keep request-query logging disabled at Caddy, ingress, API and Discovery. Validate Google setup using the [provider guide](../operations/provider-eligibility.md). No changes to existing registration, proxy, PostgreSQL or Redis configuration are required.

### Z.ai provider and schema 0007

Schema 0007 registers Z.ai as a disabled provider. It changes no existing rows. An administrator enables Z.ai only after staging verification with a live key. The upgrade script now records `PREVIOUS_DB_REVISION` in the rollback state. Rollback requires the database to be at that revision, so it refuses to restore older images while a newer schema is active.

To return from 0007 to a 0006 release, stop writes, then run `alembic downgrade 0006` with the new migrate image, as in the 0006 procedure below. The downgrade removes the Z.ai provider row only if no credential or model references it. A retained row is ignored by 0006 code. Then run the application rollback with the pre-upgrade state file.

### Recovery from 0006 to the previous 0005 release

1. Rehearse against the encrypted backup restored to an isolated database. Confirm that the previous API release expects 0005 and that 0006 downgrade drops only Google link storage and its constraint. Retain the recovery key and a separate current off-host backup to preserve the new encrypted links if needed.
2. In a separately approved maintenance window, stop writes through the NOVA API and disable access to Google linking. Use the already pulled, digest-verified **new** migrate image that contains revision 0006. Set `reviewed_main_sha` to its SHA.
3. Run the downgrade in the NOVA project only.

   ~~~sh
   sudo env NOVA_MIGRATE_IMAGE_TAG="$reviewed_main_sha" docker compose \
     -p nova-ai --env-file /etc/nova-ai/.env -f compose.yaml -f compose.production.yaml \
     run --rm --no-deps --pull never migrate alembic downgrade 0005
   ~~~

4. Verify the database revision is 0005 and run the application rollback above with the pre-upgrade state file. Check API readiness and OpenRouter routing. Google links must be re-established after any future upgrade. If the downgrade or previous release health checks fail, stop and use the reviewed backup restore/cutover procedure.

Automatic requests require a healthy Redis connection for candidate cooldowns. Inspect gateway container exit code, OOMKilled state, health probe status and bounded logs if readiness fails. Gateway dependencies for CI and the container are pinned in services/ai-router/requirements.txt.
