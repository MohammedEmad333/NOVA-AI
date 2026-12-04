# Product implementation and release gates

PR #2 builds on the foundation branch. The foundation's synchronous chat endpoint, revocable session scheme, authenticated credential envelope, audit and usage tables remain in use. The prioritized review found the following release blockers.

| Priority | Foundation finding | Product change |
| --- | --- | --- |
| Critical | The application role could write administrator privileges and initial provisioning relied on manual SQL | Migration 0002 restricts runtime role-column privileges. A migration-owner command atomically claims a permanent singleton before promoting a verified user. |
| Critical | A global catalog implied access without verifying the user's key | Discovery returns candidates. An explicit 32-output-token probe with that credential grants access to an individual provider/model for 24 hours. Key replacement clears grants. |
| Critical | The API had direct egress | The API joins only private data and gateway networks. Ingress publishes the localhost API port. A discovery relay chooses from fixed HTTPS endpoints and LiteLLM handles inference. The mail worker handles SMTP. |
| High | SSE buffered the full reply, and simultaneous submissions could race | A durable turn reservation precedes inference. Async HTTP reads yield ordered text deltas. Disconnect closes the upstream request, persists received text and records the outcome. |
| High | Unverified email could sign in, including existing sessions | Registration defaults closed. Email confirmation sets the final password. Existing sessions require a verified, active owner. Durable mail jobs support verification and password recovery. |
| Product | Both clients stopped at credential management | Web and Android share credential verification, model selection, persisted chat, rendering, history and SSE. |

## Model discovery

Users can register OpenRouter, Groq and Gemini credentials. Model verification uses the owner’s key for discovery and a bounded 32-output-token chat probe. For OpenRouter, discovery requires an approved chat variant, text output and explicit zero prices including prompt and completion. The user must verify each desired model. Only enabled, available models with a fresh credential-specific grant (24 hours) are considered. Changing the key clears its grants. Catalog pagination is limited to the first upstream page.

Groq and Gemini require a Free-tier declaration. NOVA currently excludes all their models from inference because an API key and an owner declaration cannot enforce a zero-charge request against a paid organization or billing-enabled project. The exact OpenRouter variants and eligibility review are recorded in [ADR 0003](../adr/0003-free-only-model-routing.md).

## Turn protocol

Web and Android default to automatic routing. A manual request supplies both credential and model IDs. The server prioritizes different eligible providers before additional candidates from the same provider. Each provider call carries the credential of the owner of the conversation. A quota or payment-required response can trigger another attempt only before the first text delta. Three total attempts are allowed. Authentication and validation failures terminate the request. Automatic routing checks Redis before selecting a candidate. Cooldowns use bounded Retry-After values from five seconds to one day with a sixty-second default.

SSE emits text deltas and a terminal done or error event. A successful done event identifies the actual provider, model and number of additional attempts. Usage records preserve available token counts and attempted models. History records the provider and model on assistant messages. A deliberate retry uses a fresh request UUID. Duplicate UUIDs return 409. Interrupted replies are excluded from future context.

The database serializes admission per owner and permits one active turn per conversation. The default policy permits two concurrent turns per user, twelve user requests per minute and 120 requests per provider per minute. The last 24 completed messages and up to 32,000 characters enter context. Each stream attempt has a 90-second deadline. Abandoned reservations expire after 300 seconds. Hard process loss can lose the in-flight prefix and final upstream accounting.

## Verification before release

All providers remain disabled after migration until an administrator enables one for controlled testing. Each live provider needs independent validation of authentication, account-specific model discovery, the selected model, a streamed turn, cancellation and an observed usage/error response. Enter an authorized test credential directly in the isolated staging client, revoke it afterward, and record only provider/model identifiers and pass/fail observations. No live provider accounts or Yalla services are needed in CI.

Before opening public registration, verify a real mailbox can receive and redeem both code types, confirm DNS and sender policy, verify backups and separate encryption-key recovery, and exercise concurrency and memory limits on ARM64. Release signing, device acceptance testing and explicit production approval remain separate gates.

## Provider key onboarding

Web links to each catalog provider’s key management page. Users enter keys through the authenticated credential form. NOVA encrypts the keys before storage. Web and Android explain the account-tier restriction during onboarding.
