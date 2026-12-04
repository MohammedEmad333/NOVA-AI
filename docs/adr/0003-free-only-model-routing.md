# 0003 Free-only model eligibility and automatic routing

Date: 2026-12-04  
Status: Accepted

## Context

Users need to continue a conversation when free capacity is exhausted. A shared platform key, a paid model alias, or an account-tier assumption would violate the BYOK and free-only requirements. Discovery and inference use different internal services.

## Decision

The server owns eligibility. The Web and Android clients default to automatic routing and can request manual routing. Each candidate must belong to the caller, use an enabled provider, have verified free pricing and have a recent credential-specific grant. The gateway receives a single model and the user's key with retries and model fallback disabled.

For OpenRouter we reviewed the catalog on 2026-12-04 and admitted three explicit chat variants. Discovery checks current availability, zero pricing and text output before verification.

- `nvidia/nemotron-3-ultra-550b-a55b:free`
- `nvidia/nemotron-3.5-super-vl:free`
- `nvidia/nemotron-3.5-lightning:free`

Groq documents free quotas for models including GPT-OSS 20B and 120B. Gemini documents tier-specific input and output prices. A Groq organization or Gemini project can enable paid usage after a credential is registered. We found no documented inference request control that binds either key to free-only prices. Credential enrollment requires owner attestation, and routing and verification withhold all models for these providers. Cross-provider regression tests model enforced free entitlements with local doubles.

Automatic requests select at most three candidates, favoring provider diversity. On quota failure Redis records an expiry keyed by owner, credential, provider and model. The API stops if cooldown storage fails. Manual requests make one attempt. Once any text has streamed, a failure closes that turn. History stores the actual assistant route, and each attempted provider contributes usage when available.

## Alternatives and consequences

Trusting the checkbox would permit charges after a billing upgrade. Matching every free suffix would admit decision-only and embedding models. Letting the gateway retry independently would obscure credential ownership, total attempts and usage. The explicit allowlist and recent verification reduce availability and require maintenance when models change. Multiple models can share provider-wide limits, so all three attempts may be exhausted. Provider availability and third-party account billing remain outside NOVA's control.

## References

- [ADR 0001, BYOK inference](0001-byok-only-provider-inference.md)
- [OpenRouter model catalog](https://openrouter.ai/api/v1/models) and [free variants](https://openrouter.ai/docs/guides/routing/model-variants/free)
- [Groq rate limits](https://console.groq.com/docs/rate-limits), [billing](https://console.groq.com/docs/billing-faqs) and [spend limits](https://console.groq.com/docs/spend-limits)
- [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and [billing tiers](https://ai.google.dev/gemini-api/docs/billing)
