# NOVA AI glossary

Terms are listed alphabetically and should be used consistently in code, UI and documentation.

- **API (Application Programming Interface):** HTTPS contract used by Web and Android clients.
- **ARM64 (AArch64):** 64-bit ARM architecture used by the Yalla host and production images.
- **Automatic free failover:** Retry a quota-limited chat turn using another eligible credential/model pair. The three-attempt budget includes the first request.
- **Billing verification:** Server checks that establish zero-price OpenRouter routing or an unbilled Google Cloud project before a model call.
- **BYOK (Bring Your Own Key):** Each NOVA AI user supplies and owns provider API credentials. NOVA AI has no shared inference credentials and does not pay provider inference charges.
- **Caddy:** Existing host HTTPS reverse proxy routing the NOVA hostname to localhost-only Web and API ingress ports.
- **Cooldown:** Redis expiry scoped to one owner, credential, provider and model after a quota response.
- **Credential:** Encrypted provider API secret owned by one NOVA AI user.
- **Free-tier attestation:** Legacy credential field recording the owner’s declaration. It has no authority over routing eligibility.
- **Gateway:** Private LiteLLM service forwarding inference with the authenticated user's credential to approved provider endpoints.
- **GHCR (GitHub Container Registry):** Private registry for versioned NOVA AI container images.
- **Existing-install upgrade:** A controlled release update for the already-running NOVA Compose project. It preserves PostgreSQL, Redis, ingress and shared-host services.
- **Google Cloud link:** A tenant-bound encrypted OAuth refresh token and project number used for fresh billing checks.
- **Inference:** Processing a prompt with a remote AI model and returning generated output.
- **Model catalog:** Provider models discovered for a particular credential. Each eligible model requires a separate verification grant.
- **Model verification grant:** A credential/model record created after an eligible model responds to a short probe. It is fresh for 7 days by default (`NOVA_MODEL_GRANT_DAYS`, 1–30), every successful reply renews it, and an expired grant is re-verified by the next chat turn.
- **Model verification probe:** A bounded, explicit inference request using the selected user's provider credential to prove that a model can return a usable response.
- **Provider:** External AI service such as Gemini, Groq, Cerebras, OpenRouter, NVIDIA, Cloudflare Workers AI or Hugging Face.
- **Runtime database role:** Restricted PostgreSQL account used by the API and mail worker; it cannot claim administrator bootstrap privileges.
- **SSE (Server-Sent Events):** HTTP streaming format for incremental assistant response events.
- **Tenant isolation:** A user can access only their own account, conversations, usage and provider credentials.
- **Turn:** One user prompt and its assistant response, including streaming and persistence lifecycle.
