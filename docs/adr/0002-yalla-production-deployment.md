# ADR 0002: Isolated ARM64 production stack on Yalla

- Date: 2026-12-02
- Status: Accepted

## Context and problem statement

NOVA AI runs on a shared Ubuntu ARM64 Yalla host that already serves unrelated production workloads. The owner explicitly selected direct production deployment and declined a separate staging environment. The deployment must not disrupt existing containers, databases, networks, Caddy sites, DNS records or volumes.

## Decision

Deploy NOVA AI as an independent Docker Compose project named `nova-ai`. It owns a separate PostgreSQL volume, Redis service and private Docker networks. Only Web and API ingress bind to loopback ports 8200 and 8201. Existing host Caddy terminates HTTPS for `nova-ai.edubridge.win` and proxies to those loopback listeners.

Build API, LiteLLM gateway and Next.js Web images on a native ARM64 GitHub Actions runner. Publish immutable source-commit SHA tags to private GHCR with SBOM/provenance metadata. Yalla only pulls these images and never builds them. A fresh read-only preflight must verify ARM64, disk/memory headroom, CPU pressure, free ports, Caddy host networking and absence of a conflicting NOVA project before first startup.

The production Compose overlay removes build contexts, pins app images to the exact SHA, applies CPU ceilings and preserves localhost-only ingress. Public registration remains disabled until the first owner account, SMTP verification/recovery, live BYOK, Web/Android and backup acceptance checks pass. Caddy reload and DNS changes are separate reviewed changes requiring explicit approval.

## Alternatives considered

1. Separate staging deployment: rejected by the owner.
2. Build application images on Yalla: rejected because it adds CPU, memory and disk pressure to the shared host.
3. Share existing PostgreSQL or Redis: rejected because it couples availability and tenant data to unrelated applications.
4. Expose container ports publicly: rejected; host Caddy remains the only public ingress.
5. Platform-owned provider credentials: rejected; the product uses strict user-owned BYOK credentials.

## Consequences, trade-offs and risks

- Direct production acceptance has less isolation than a separate staging environment. Keep registration closed and restrict initial access.
- The host has two CPU cores and unrelated workloads. Configured CPU quotas are ceilings, not performance guarantees; stop if fresh preflight or observed load is unsafe.
- Provider tests use the owner's own credentials and may incur provider charges.
- Rollback requires a previously recorded image SHA and a reviewed database recovery plan. Migration 0002 must not be blindly downgraded.
- Maintain encrypted off-host database backups and a separately protected recovery copy of NOVA_MASTER_KEY.
- Existing projects and Caddy sites remain outside the NOVA Compose project and must not be modified by NOVA deployment scripts.

## References

- `docs/deployment/yalla.md`
- `docs/operations/runbook.md`
- `docs/operations/release-acceptance.md`
- `docs/adr/0001-byok-only-provider-inference.md`
- `compose.yaml`
- `compose.production.yaml`
