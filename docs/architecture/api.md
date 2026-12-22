# API and provider integration

The contract snapshot is [openapi.json](../../packages/shared-types/openapi.json). Running FastAPI serves it at /api/openapi.json with interactive documentation at /api/docs. Export using `PYTHONPATH=services/api python packages/shared-types/export.py` with DATABASE_URL and REDIS_URL configured. CI checks snapshot drift.

Send JSON and X-Nova-Request: 1 on mutations. Browser requests must originate from PUBLIC_ORIGIN. A successful POST /api/sessions sets the cookie. Android uses POST /api/mobile/sessions (its `expires_in` is the session lifetime, 30 days by default) and Authorization: Bearer on subsequent requests; using a bearer session renews it at most once a day. DELETE /api/sessions revokes the current token.

| Resource | Behavior |
| --- | --- |
| /api/accounts and /api/accounts/redeem | Register and redeem a single-use verification or recovery code |
| /api/credentials, /{id}, /{id}/test | Add, list safe metadata, replace, delete, test model discovery |
| /api/credentials/{id}/google-link | Begin browser-session-bound Google OAuth or delete the stored link and its model grants |
| /api/providers and /api/models | Registered providers and available models |
| /api/conversations and /{id}/messages | Create, list, delete, paginate or send a turn. Pass content and optionally routing_mode. Manual requests also require credential_id and model_id. Automatic routing checks eligible grants across the tenant’s providers. |
| /api/usage | Paginated request outcomes and upstream token counts |
| /api/admin/* | Enumerate users, enable/disable ordinary accounts, configure providers and models, list audit events and aggregate usage |
| /api/health/live and /api/health/ready | Process liveness and database migration/Redis readiness |

Collection offsets start at zero. Messages default to 50 per page with a maximum of 100. POST messages?stream=true requires request_id and emits delta events followed by done or error. Revision 0002 streams incremental deltas. See [the product protocol](product.md). Missing or foreign-owned credentials return the same 404. Rejected keys return 422, quota/rate errors 429, unavailable, timed-out or invalid upstreams 503 (never 502/504, which Cloudflare replaces with its own page) and disabled providers/models 409.

## Billing and routing errors

Catalog testing returns discovered models, models that can be probed, and a billing status. Each dispatch rechecks the grant and catalog. Gemini also checks live Google project billing through Discovery. Its OAuth callback is a browser redirect with a fixed public origin and an opaque status. The callback never sends token material to a client.

| Detail | Meaning |
| --- | --- |
| `free_models_unavailable` | No eligible grant is available |
| `free_models_exhausted` | The remaining free attempts failed due to quota |
| `free_models_temporarily_unavailable` | Eligible models are cooling down |
| `provider_billing_verification_required` | The Gemini credential needs a Google link |
| `provider_billing_verification_unavailable` | Required billing evidence is inaccessible, unsupported or invalid |
| `google_cloud_billing_linked` / `google_cloud_project_changed` | The linked project fails the live billing policy |
| `model_verification_expired` | Verify the model again |
| `provider_unavailable` / `provider_authentication_rejected` | Service is unavailable or the credential was rejected |

## Provider onboarding

See [provider verification, credential scope and release gates](product.md).
