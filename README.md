# NOVA AI

NOVA AI is a Web and Android foundation for user-funded AI inference. Each completion requires a signed-in user, their own stored provider credential, and an available model registered for that provider. All seven provider entries start disabled. Seven provider adapters support discovery and chat. Live provider acceptance is pending. See [product behavior and release gates](docs/architecture/product.md).

| Component | Entry point |
| --- | --- |
| FastAPI, PostgreSQL migrations, accounts, credential vault, chats, usage and admin API | services/api |
| LiteLLM Proxy configuration | services/ai-router |
| Next.js account and credential management | apps/web |
| Flutter Android account and credential management | apps/mobile |
| Exported OpenAPI contract and browser client | packages/shared-types, packages/api-client |
| Isolated Compose project and host preflight | compose.yaml, infrastructure/docker |

## Local verification

Use Python 3.12, Node 24 and Flutter 3.50.1. Point DATABASE_URL and REDIS_URL at disposable PostgreSQL and Redis instances. The migration round trip deletes the foundation tables in the selected database. CI provisions new services for this purpose.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r services/api/requirements.txt pytest ruff
export PYTHONPATH="$PWD/services/api"
export NOVA_MASTER_KEY="$(openssl rand -base64 32)" GATEWAY_TOKEN="$(openssl rand -hex 32)"
alembic -c services/api/alembic.ini upgrade head
pytest -q tests
ruff check services tests packages/shared-types
(cd apps/web && npm ci && npm run lint && npm run build)
(cd apps/mobile && flutter pub get --enforce-lockfile && flutter analyze && flutter test)
```

Run the proxy forwarding test in a separate Python environment with the gateway dependency from its Dockerfile installed. From repository root run `python tests/proxy_forwarding.py`. The test starts a loopback proxy and mock upstream. Web sessions require HTTPS. The web client uses same-origin /api routing. Android accepts an HTTPS API origin through `--dart-define=NOVA_ORIGIN=https://your-test-host`.

## Review and operation

- [Architecture, decisions and schema](docs/architecture/foundation.md)
- [API conventions and provider onboarding](docs/architecture/api.md)
- [BYOK design and threat boundaries](docs/security/byok.md)
- [Host checks, environment and deployment](docs/deployment/yalla.md)
- [Backups, recovery and incident response](docs/operations/runbook.md)
- [Verification and remaining work](docs/operations/verification.md)

The production image workflow checks out the triggering main commit and verifies the published ARM64 manifests and revision labels. See [release acceptance](docs/operations/release-acceptance.md) for the separate deployment-identity check.
