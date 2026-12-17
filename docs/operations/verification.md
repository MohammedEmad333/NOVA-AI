# Foundation verification

| Check | Observed in the engineering workspace |
| --- | --- |
| Backend | 10 pytest cases passed with PostgreSQL 16.2 and Redis 6.2.14. They exercise registration, sessions, RBAC, admin operations, tenant isolation, credential encryption and owner binding, replacement/deletion, log/validation redaction, model discovery, provider errors, missing keys, conversation pagination, usage, throttling and health. |
| Schema / recovery | Alembic upgrade, downgrade to base and second upgrade passed on a disposable database. A custom-format pg_dump restored into a separate local database. The restored schema was 0001 with nine test accounts. |
| Gateway | Real LiteLLM Proxy 1.111.1 sent two different synthetic per-request keys to a loopback OpenAI-compatible upstream configured as Groq. No live provider account was used. |
| Web | ESLint and the Next.js production build passed. The standalone Node server returned the sign-in page over local HTTP. npm audit reported zero known findings for the resolved lockfile. |
| Mobile | Flutter 3.50.1 analysis and one English/Arabic RTL widget test passed. Local APK assembly was blocked by an absent Android SDK. CI includes a debug APK build. |
| Infrastructure | Docker Compose v2.39.4 configuration validation passed. The workspace has no Docker daemon for an image build or full-stack container test. No Yalla or production network configuration was inspected or changed. |
| Security | Gitleaks reported no leaks in the staged file snapshot. Separate API and LiteLLM gateway pip-audit runs found no known vulnerabilities in their resolutions. Review the CI scan results for the submitted revision. |

## Local memory observations

The x86-64 development run reported 79,656 KiB RSS for a ready API process, 78,296 KiB for the web process serving the sign-in page, 16,352 KiB for the PostgreSQL parent and 3,112 KiB for Redis. The mock forwarding exercise measured a 419,488 KiB high-water mark for the gateway process. The PostgreSQL figure excludes child processes. These single-process snapshots do not measure container working sets, ARM64 behavior, build memory or concurrent production load.

## Outstanding release gates

- No provider is verified against a live account. Keep providers disabled pending authorized staging verification.
- Rehearse image builds, full Compose startup, reverse proxy paths, backups with real key recovery, migration permissions, concurrency and resource limits on isolated ARM64 infrastructure.
- Complete SMTP delivery verification, self-service recovery UI, release signing and device testing. Email verification is recorded and does not currently gate login.
- Implement incremental upstream streaming, idempotent inference requests and conversation-turn serialization before relying on those semantics. Today the stream is buffered and a replay can create a second billable request.
- Validate production Caddy configuration, DNS, host capacity and ports using a fresh Yalla preflight. Deployment, DNS and Caddy reload are separate approvals.
- Remove the temporary `pip-audit` ignores for orjson 3.13.0 (PYSEC-2026-4403 to 4406) in `.github/workflows/foundation.yml` once orjson ships a fixed release, then pin it in `services/ai-router/requirements.txt` and rebuild the gateway image.
