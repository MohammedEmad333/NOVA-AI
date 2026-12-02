# ADR 0001: BYOK-only provider inference behind a private gateway

- Date: 2026-12-02
- Status: Accepted

## Context and problem statement

NOVA AI is a public multi-user Web and Android application. Users need access to external AI providers without making the platform owner responsible for shared inference keys, provider quotas or model charges. Provider credentials are sensitive tenant-owned data.

## Decision

NOVA AI uses strict Bring Your Own Key (BYOK). Each user supplies provider credentials. FastAPI encrypts credentials at rest with AES-256-GCM and authenticated associated data binding owner, provider and credential ID. A private LiteLLM gateway and provider adapters route requests to fixed approved provider destinations with only the authenticated user's credential. There are no platform-owned inference keys, shared keys, cross-user fallback routes or silent credential substitution.

Models are visible to a user only after explicit verification with that credential. The UI must not describe a model as free unless verified pricing metadata supports the claim.

## Alternatives considered

1. Platform-owned shared keys: rejected due to shared cost, quota and abuse risk.
2. Direct provider calls from clients: rejected because it exposes credentials and weakens tenant isolation.
3. Self-hosted models: rejected for the initial release because the owner chose API-only inference.

## Consequences, trade-offs and risks

- Users need eligible provider accounts and remain responsible for provider terms, quotas and charges.
- Provider adapters require independent verification; synthetic tests do not prove live access.
- API and gateway processes can access plaintext credentials in memory during requests; host and Docker administrators remain privileged.
- Provider failures are returned to the owning user; no shared-key fallback is permitted.
- Database backups containing encrypted keys require a separately protected recovery key.

## References

- `docs/security/byok.md`
- `docs/architecture/foundation.md`
- `docs/architecture/product.md`
