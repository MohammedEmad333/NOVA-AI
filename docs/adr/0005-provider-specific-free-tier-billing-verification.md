# ADR 0005 — Provider-specific free-tier billing verification

- Date — 2026-12-07
- Status — Proposed
- Related decision — [ADR 0003](0003-free-only-model-routing.md) remains Accepted pending owner review.

## Context

An API key can remain valid after an organization or project upgrades. A catalog response proves model availability and may provide price metadata. Credential ownership and an owner declaration do not establish a provider's billing policy. The existing deployment has approved OpenRouter grants and uses schema 0005.

## Decision

- Preserve the exact OpenRouter allowlist in ADR 0003. Require a fresh catalog entry with explicit zero prompt and completion prices, zero values for every other reported price and text generation. Send one exact model and documented NVIDIA endpoint tag, with zero prompt and completion price ceilings. Disable provider and gateway fallbacks, and opt out of paid-capable default plugins.
- Allow standard text chat with `gemini-3.1-flash-lite` only. Resolve the supplied key to its project through the linked Google identity. Immediately before each verification probe and inference, resolve the key again and fetch Cloud Billing information. Require an explicit disabled flag and empty billing account name. The project number must match the linked project. Treat missing values, denied access and inconsistent responses as ineligible. Google checks and catalog requests use the private discovery relay.
- Keep Groq and Cloudflare catalog-only. An owner declaration, a low rate limit, a remaining usage estimate or a subscription response with ambiguous product or plan fields cannot authorize inference. Cerebras and NVIDIA NIM remain evaluation candidates.
- Route from the user's own enabled and available credential/model grants. Prefer distinct providers, recheck policy at dispatch, use bounded quota cooldowns, and allow up to three attempts. Stop failover after text or an authentication failure.

## Alternatives considered

Credential-owner declarations, spend alerts, prepaid balances, snapshots of a remaining quota and auto-selecting a provider's advertised free model would increase coverage while allowing paid or unknown routes. Provider-wide credit purchases and Google write scopes are outside the decision. Only eligible OpenRouter variants can serve requests when Google verification is unconfigured or fails.

## Security implications

Google links use OAuth authorization code with PKCE S256, single-use Redis state, browser binding and exact callback origin. Google delivers the code in an HTTPS form body and Discovery uses the LookupKey RPC to keep the key out of the URL. NOVA verifies the initiating session and tenant credential at callback and encrypts the refresh token using separate AES-GCM associated data. Migration 0006 grants access to only the new table and binds link ownership to the credential with a composite foreign key.

## Billing implications

Only the explicit model variant or a fresh verified unbilled project qualifies. A Cloud Billing GET and a Gemini request are separate operations. Google does not expose a conditional inference option that atomically enforces the billing snapshot. Operators must use dedicated, unbilled projects and keep linking disabled where administrators may concurrently change billing or where atomic provider-side enforcement is required. A previously granted model or Google OAuth link is insufficient proof on its own.

## Operational consequences

Configure a Google OAuth web client and exact HTTPS callback before enabling Google linking. Verify operator access, inspect the provider-policy reasons and keep production changes under release review. Migration 0006 adds encrypted Google links. Downgrading to 0005 drops those links, while retaining credentials and chat history. Follow the [Yalla recovery procedure](../deployment/yalla.md).

## Official references

- [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite) and [Gemini billing](https://aistudio.google.com/docs/billing).
- [Google OAuth web flow](https://developers.google.com/identity/protocols/oauth2/web-server), [API Keys Lookup](https://docs.cloud.google.com/api-keys/docs/reference/rest/v2/keys/lookupKey) and [Cloud Billing project verification](https://docs.cloud.google.com/billing/docs/how-to/verify-billing-enabled).
- [OpenRouter free variants](https://openrouter.ai/collections/free-models/) and [provider routing controls](https://openrouter.ai/docs/guides/routing/provider-selection).
- [Provider documentation and troubleshooting](../operations/provider-eligibility.md).
