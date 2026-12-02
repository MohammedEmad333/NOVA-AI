# Architecture decisions

1. Use one FastAPI service for account, catalog, credential, conversation, usage and administration endpoints. Catalog lookups and transactional writes share PostgreSQL. A separate model-catalog container would add another service to the two-core host. Keep the interfaces in the API. Mail delivery currently runs as an operator command. Introduce a durable worker when asynchronous jobs are implemented.
2. Use revocable opaque sessions. Web uses a host-only secure cookie, Android holds a bearer token in process memory. PostgreSQL stores only token digests. Expiry is 24 hours. Disabling an ordinary user or recovering their account revokes sessions.
3. Use LiteLLM as a private HTTP gateway. A provider adapter owns the destination, model mapping, key injection and response validation. API requests cannot supply an upstream base URL. The internal gateway token authenticates the service separately from each user's upstream key.
4. Place the databases on a private Docker network. The gateway has its own egress and API network. Host Caddy reaches the web and API over two loopback ports. PostgreSQL owns the only durable application volume. Redis holds short-lived request counters. A cache restart resets those counters.
5. Persist completed chat turns atomically as two messages. Fetch the latest 12 messages for context. Usage records capture the outcome of each attempted upstream completion even if chat persistence later fails. A timeout can leave the upstream billable outcome unknown. Avoid automatic retries. Concurrent requests can see the same prior history. Streaming currently delivers a completed result as SSE followed by a done event.

## Database schema

| Table | Identity, relationships and retention |
| --- | --- |
| users | UUID string, unique normalized email, Argon2id hash, role, active and verified flags |
| sessions | SHA-256 digest of a random session token, owner and expiry |
| account_tokens | Single-use verification/recovery digest, owner, purpose and expiry |
| credentials | ID, owner, provider, display label and nonce-prefixed authenticated ciphertext |
| providers / models | Stable provider ID, enabled flag, provider-scoped upstream ID, capabilities, optional context window, availability and pricing classification |
| conversations / messages | Ownership on both tables. Composite foreign key prevents cross-owner message attachment. Conversation deletion cascades to messages. Message timestamps use epoch microseconds. |
| usage | User, provider, model, latency, safe outcome and optional provider-reported token counts. Unknown usage stays null. |
| audit | User acting, event type and epoch seconds. Contains no message bodies or credential material. |

Migration 0001 freezes the schema in schema_v1.py. Future revisions must preserve that file and describe changes in a new revision. Public registration always assigns the user role. Bootstrap an administrator only after verifying the intended account identity out of band, using a narrowly scoped database transaction on NOVA.
