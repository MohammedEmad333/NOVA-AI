# API and provider integration

The contract snapshot is [openapi.json](../../packages/shared-types/openapi.json). Running FastAPI serves it at /api/openapi.json with interactive documentation at /api/docs. Export using `PYTHONPATH=services/api python packages/shared-types/export.py` with DATABASE_URL and REDIS_URL configured. CI checks snapshot drift.

Send JSON and X-Nova-Request: 1 on mutations. Browser requests must originate from PUBLIC_ORIGIN. A successful POST /api/sessions sets the cookie. Android uses POST /api/mobile/sessions and Authorization: Bearer on subsequent requests. DELETE /api/sessions revokes the current token.

| Resource | Behavior |
| --- | --- |
| /api/accounts and /api/accounts/redeem | Register and redeem a single-use verification or recovery code |
| /api/credentials, /{id}, /{id}/test | Add, list safe metadata, replace, delete, test model discovery |
| /api/providers and /api/models | Registered providers and available models |
| /api/conversations and /{id}/messages | Create, list, delete, paginate or send a turn. Pass credential_id, content and optionally model_id. Automatic selection chooses the first available ID for the credential's provider. |
| /api/usage | Paginated request outcomes and upstream token counts |
| /api/admin/* | Enumerate users, enable/disable ordinary accounts, configure providers and models, list audit events and aggregate usage |
| /api/health/live and /api/health/ready | Process liveness and database migration/Redis readiness |

Collection offsets start at zero. Messages default to 50 per page with a maximum of 100. POST messages?stream=true emits a message event with JSON content and then done. The upstream call currently completes before this stream starts. Missing or foreign-owned credentials return the same 404. Rejected keys return 422, quota/rate errors 429, unavailable upstreams 502 and disabled providers/models 409.

## Provider onboarding

Gemini, Groq, Cerebras, OpenRouter, NVIDIA, Cloudflare Workers AI and Hugging Face have registry identities. Only Groq has candidate adapter code. It lists models at the fixed HTTPS Groq endpoint. LiteLLM receives an internal service token and a per-request upstream key, and translates the Groq model alias to the fixed OpenAI-compatible endpoint. The two-key proxy test exercises this configuration against a local mock.

For each new adapter implement catalog and infer, restrict upstream hosts, declare supported capabilities, and map authentication, exhaustion, timeouts and malformed replies to safe codes. Include provider-specific account identifiers as validated credential fields if required. Never accept arbitrary URLs. Verify two-user forwarding and isolation in CI. Before enabling a provider, exercise real authentication, catalog and one authorized low-cost inference in staging, verify usage and revoke the test key. Keep unknown context windows null and pricing unknown until verified against the actual hosted offering. Do not publish user keys or transcripts as evidence.
