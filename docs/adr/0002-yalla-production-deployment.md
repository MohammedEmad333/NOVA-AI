# ADR 0002: Isolated ARM64 production stack on Yalla

- Date: 2026-12-02
- Status: Accepted

## Context and problem statement

NOVA AI is deployed on a shared Ubuntu ARM64 Yalla host with unrelated production workloads. The owner selected direct production deployment and explicitly rejected a separate staging environment. NOVA must not interfere with existing containers, databases, networks, Caddy sites or DNS records.

## Decision

Run NOVA as its own Docker Compose project named `nova-ai`, with an independent PostgreSQL volume, Redis instance and private Docker networks. Bind Web and API ingress only to loopback ports 8200 and 8201. Existing host Caddy terminates HTTPS for `nova-ai.edubridge.win` and proxies to those loopback ports.

Build API, gateway and Web images on a native ARM64 GitHub Actions runner and publish immutable commit-SHA tags to private GHCR. Yalla pulls reviewed images and never builds them. Apply per-container memory and CPU limits, run a fresh read-only preflight, and keep public registration disabled until account, mailbox, provider and recovery checks pass.

Caddy reload and DNS changes require review of the exact proposed change and explicit approval. Existing services and data remain outside the NOVA Compose project.

## Alternatives considered

1. Separate staging deployment: rejected by owner.
2. Build images on Yalla: rejected to avoid CPU, memory and disk pressure on the shared production host.
3. Share existing PostgreSQL or Redis: rejected due to coupling and tenant-data isolation concerns.
4. Expose container ports publicly: rejected; host Caddy is the only public ingress.

## Consequences, trade-offs and risks

- Production verification occurs on the production hostname with registration initially closed. Live provider calls may incur the owner's provider charges.
- Rollback uses a previously recorded image SHA and reviewed database recovery procedure; never run global Docker cleanup.
- The two-core host has existing workloads; CPU quotas and live pressure checks are required. If preflight fails, stop.
- Direct production launch has less safety margin than staging. Restrict initial access and do not open public registration until acceptance passes.
- Maintain off-host encrypted database backups and a separately protected NOVA master-key recovery copy.

## References

- `docs/deployment/yalla.md`
- `docs/operations/runbook.md`
- `docs/operations/release-acceptance.md`
- `compose.yaml`
- `compose.production.yaml`
