# Product implementation and release gates

PR #2 builds on the foundation branch. The foundation's synchronous chat endpoint, revocable session scheme, authenticated credential envelope, audit and usage tables remain in use. The prioritized review found the following release blockers.

| Priority | Foundation finding | Product change |
| --- | --- | --- |
| Critical | The application role could write administrator privileges and initial provisioning relied on manual SQL | Migration 0002 restricts runtime role-column privileges. A migration-owner command atomically claims a permanent singleton before promoting a verified user. |
| Critical | A global catalog implied access without verifying the user's key | Discovery returns candidates. An explicit one-output-token probe with that credential grants access to an individual provider/model for 24 hours. Key replacement clears grants. |
| Critical | The API had direct egress | The API joins only private data and gateway networks. Ingress publishes the localhost API port. A discovery relay chooses from fixed HTTPS endpoints and LiteLLM handles inference. The mail worker handles SMTP. |
| High | SSE buffered the full reply, and simultaneous submissions could race | A durable turn reservation precedes inference. Async HTTP reads yield ordered text deltas. Disconnect closes the upstream request, persists received text and records the outcome. |
| High | Unverified email could sign in, including existing sessions | Registration defaults closed. Email confirmation sets the final password. Existing sessions require a verified, active owner. Durable mail jobs support verification and password recovery. |
| Product | Both clients stopped at credential management | Web and Android share credential verification, model selection, persisted chat, rendering, history and SSE. |

## Model discovery

The seven configured providers are Gemini, Groq, Cerebras, OpenRouter, NVIDIA, Cloudflare Workers AI and Hugging Face. Their adapters share the OpenAI-compatible chat transport. Discovery uses provider-specific fixed hosts. OpenRouter and Hugging Face additionally call the credential identity endpoint. Cloudflare takes a 32-character hexadecimal account ID and token entered together as account_id:token; the credential vault encrypts the whole value. Its account-specific endpoints are constructed by the adapter. No user controls a base URL.

POST /api/credentials/{id}/test lists candidate model identifiers; some upstream model lists are public. POST /api/credentials/{id}/verify-model sends an explicit inference request capped at 32 output tokens using that key. This bounded probe accommodates reasoning models that may spend several tokens before returning visible content. The operation can incur provider charges. GET /api/models?credential_id=... returns only active, recently proven credential/model pairs belonging to the session owner. A successful real stream marks streaming support for the pair. Unknown price, context size, streaming capability or token counts stay unknown. Catalog pages with cursors are currently limited to the first upstream page. Provider-side entitlement changes can occur after verification. On rejection, rotate/test the key or choose another verified model.

## Turn protocol

POST /api/conversations/{id}/messages?stream=true requires content, credential_id, model_id (or automatic selection) and a client-generated UUID request_id. SSE emits delta events with text followed by done, or a safe error. An interrupted transport does not imply zero provider usage. A second submission of the same UUID returns 409. A deliberate retry starts a new billable turn with a new UUID. Clients reload persisted history after the turn. An interrupted assistant reply is labeled with its outcome and excluded from future context.

The database serializes reservation checks per owner. One active turn per conversation and the configured per-user concurrency limit apply across API processes. The default policy allows two concurrent requests per user, twelve inference requests per user per minute and 120 per provider per minute. PUT /api/admin/limits adjusts these thresholds. The last 24 completed messages and at most 32,000 characters, including the new prompt, enter model context. Stream requests have a 90-second total deadline. A crashed worker's reservation expires after 120 seconds. Hard process loss can lose the in-flight prefix and final upstream accounting. Usage comes from the provider when available. It does not represent platform funds.

## Verification before release

All providers remain disabled after migration until an administrator enables one for controlled testing. Each live provider needs independent validation of authentication, account-specific model discovery, the selected model, a streamed turn, cancellation and an observed usage/error response. Enter an authorized test credential directly in the isolated staging client, revoke it afterward, and record only provider/model identifiers and pass/fail observations. No live provider accounts or Yalla services are needed in CI.

Before opening public registration, verify a real mailbox can receive and redeem both code types, confirm DNS and sender policy, verify backups and separate encryption-key recovery, and exercise concurrency and memory limits on ARM64. Release signing, device acceptance testing and explicit production approval remain separate gates.

## Provider key onboarding

The Web credential form exposes a provider-specific **Get API Key** link beside the provider selector. The destination follows the currently selected provider and opens in a separate tab so the NOVA AI form remains available. Supported destinations are Gemini AI Studio, Groq Console, Cerebras Cloud, OpenRouter Keys, NVIDIA Build settings, Cloudflare API Tokens, and Hugging Face token settings. Cloudflare Workers AI credentials require the user's 32-character account ID and token entered together as `account_id:token`; the UI reminds the user of this format. These links are navigation shortcuts only: NOVA AI does not create provider accounts or keys on the user's behalf. The secret is entered into the existing credential form and sent to NOVA AI over the authenticated HTTPS same-origin API for encryption and storage.
