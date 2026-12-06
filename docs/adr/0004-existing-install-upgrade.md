# ADR 0004: Safe in-place upgrades for the existing Yalla installation

- Date: 2026-12-06
- Status: Accepted

## Context

NOVA AI already runs as a Docker Compose project on the shared Yalla ARM64 host. The host also runs EduBridge, Masari, Caddy, and other independent projects. The fresh-install bootstrap intentionally rejects existing containers and occupied ports. Reusing it for a release update would be unsafe.

The current NOVA deployment uses a mixed set of immutable application image revisions. Its PostgreSQL database is on migration 0003 and the PR #7 application release requires additive migrations 0004 and 0005.

## Decision

Use a dedicated existing-install upgrade workflow that requires a fresh AES-256 encrypted database/configuration backup and a checksum-verified off-host copy; validates the decrypted archive and PostgreSQL dump; pulls only approved immutable ARM64 images; applies additive migrations before replacing application containers or persisting new image tags; updates only NOVA application services with Compose `--no-deps`; records prior per-service image references, including the migration image; and provides application-only rollback without automatically downgrading the database schema.

## Rationale

This approach avoids a second Compose stack, preserves the existing database volume and host routing, and accommodates a deployment whose services currently run different immutable image revisions. A fresh backup and exact image digest verification reduce the chance of deploying an unverified or unrecoverable release.

## Alternatives considered

- Re-run the first-install `preflight.sh` and `start.sh`: rejected because those scripts deliberately reject an existing installation.
- Run an unrestricted `docker compose up`: rejected because it may recreate dependencies or shared services and does not explicitly preserve the current mixed image set.
- Use floating tags such as `latest`: rejected because they are mutable and cannot provide a deterministic rollback target.
- Automatically downgrade the database on application rollback: rejected because downgrade can discard new metadata and complicate recovery. The migrations are additive, so the first rollback action is to restore the prior application images while retaining the newer schema.

## Consequences, trade-offs, and risks

- Application services are updated sequentially; a short period of mixed application versions may occur during rollout.
- Migrations are applied while the old application remains running, so they must remain additive and backward-compatible.
- Application rollback does not restore data written after the backup and does not downgrade schema. A separate, explicitly reviewed database restore/cutover is required for database corruption or incompatible schema changes.
- The procedure depends on private GHCR read access for the connected GitHub identity on the host.
- The backup passphrase must be stored separately from the encrypted archive.

## References

- `docs/deployment/yalla.md`
- `infrastructure/docker/backup-existing.sh`
- `infrastructure/docker/upgrade-existing.sh`
- `infrastructure/docker/rollback-existing.sh`
- ADR 0002: Yalla production deployment
- ADR 0003: Free-only model routing
