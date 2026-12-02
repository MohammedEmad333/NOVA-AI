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

Collection offsets start at zero. Messages default to 50 per page with a maximum of 100. POST messages?stream=true requires request_id and emits delta events followed by done or error. Revision 0002 streams incremental deltas. See [the product protocol](product.md). Missing or foreign-owned credentials return the same 404. Rejected keys return 422, quota/rate errors 429, unavailable upstreams 502 and disabled providers/models 409.

## Provider onboarding

See [provider verification, credential scope and release gates](product.md).
