# NOVA AI production acceptance checklist

This is an operator-run checklist for a controlled direct-production launch. It is not evidence that a provider, mailbox, device, or production host has passed. Record only timestamps, app commit, provider/model identifiers, result, latency, and sanitized error category. Never record API keys, bearer tokens, verification codes, message bodies containing personal data, or screenshots of secret fields.

## Safety rules

- Public registration remains disabled until the owner explicitly opens it.
- Use only API credentials owned by the tester and authorized for use through NOVA AI.
- Enter credentials directly into the HTTPS production client. Never paste them into chat, GitHub issues, PR comments, terminal commands, shell history, or CI variables.
- Provider model verification sends a real inference request and may incur charges or consume quota. Use a low-cost, short test prompt and confirm provider pricing/terms first.
- Enable and test one provider at a time.
- Revoke or rotate temporary credentials after testing.
- Use a dedicated owner-controlled account and avoid real user data during acceptance.

## A. Production infrastructure

- [ ] PR #1 and PR #2 are merged in dependency order.
- [ ] Production image workflow succeeded on the exact main commit.
- [ ] API, gateway and Web GHCR image tags are immutable SHA tags and target linux/arm64.
- [ ] Image digests and source SHA are recorded. Each package is private and the approved deployment identity can read all three digests.
- [ ] Full-history Gitleaks and dependency audits pass on the reviewed PR head. The four fingerprint exceptions in `.gitleaksignore` cover historical synthetic image tags in Compose assertions.
- [ ] Fresh Yalla preflight passed immediately before deployment.
- [ ] Compose project is named nova-ai and has independent PostgreSQL volume, Redis and private networks.
- [ ] PostgreSQL, Redis, API and gateway are not publicly exposed.
- [ ] Web and API ingress bind only to 127.0.0.1 ports 8200 and 8201.
- [ ] Protected production env file is root-owned mode 0600 and absent from Git.
- [ ] Database owner password, runtime DB password, master key and gateway token are distinct.
- [ ] Master key recovery copy is stored separately in an approved encrypted vault.
- [ ] Backup is encrypted, stored off-host and restore is rehearsed against a separate database.
- [ ] Only the NOVA Compose project was started or modified.
- [ ] Caddy exact diff was reviewed and validated; no unrelated site block changed.
- [ ] DNS record and proxy mode were explicitly approved and verified.
- [ ] HTTPS and API/Web readiness checks pass.

## B. Account and mailbox acceptance

- [ ] Public registration is closed by default.
- [ ] First administrator is provisioned through the one-time protected operator CLI.
- [ ] Admin role and admin endpoints are verified.
- [ ] SMTP is configured with implicit TLS on port 465.
- [ ] A real mailbox receives an email verification message.
- [ ] A valid code verifies the intended account.
- [ ] Expired, malformed, reused, and wrong-purpose codes are rejected.
- [ ] Unverified accounts cannot create sessions.
- [ ] Password recovery email arrives and a valid code changes the password.
- [ ] Password recovery revokes existing sessions.
- [ ] Invalid or expired recovery codes do not change account state.

## C. Provider acceptance (repeat independently for each provider)

Providers: Gemini, Groq, Cerebras, OpenRouter, Z.ai, NVIDIA, Cloudflare Workers AI, Hugging Face.

For each provider:

- [ ] Confirm the provider is enabled by an administrator for controlled testing.
- [ ] Add the tester's own credential through the HTTPS UI.
- [ ] Confirm the secret is never shown again after save.
- [ ] Run credential discovery and verify the account is accepted.
- [ ] Confirm returned model candidates belong to this credential's provider.
- [ ] Select one model after checking current pricing and limits.
- [ ] Explicitly verify the model. This sends a real, potentially billable request.
- [ ] Send a short chat and receive incremental streamed chunks.
- [ ] Confirm the selected user's own credential was used.
- [ ] Cancel a second request and confirm the upstream stream closes and partial output is labelled accurately.
- [ ] Test an invalid credential and confirm a sanitized error.
- [ ] Test quota/rate-limit handling only through a safe provider-supported test path; do not deliberately exhaust a real account.
- [ ] Delete the credential and confirm its model grant disappears.
- [ ] Disable the provider after its test.

Cloudflare credentials use the documented account-ID and API-token format in the secure UI. Treat the combined value as one secret. Never put it in a URL or command line.

A synthetic CI mock test is not a live-provider pass. Record per provider: provider ID, model ID, discovery pass/fail, verification pass/fail, streamed chat pass/fail, cancellation pass/fail, sanitized error category, latency and date.

## D. Web acceptance

- [ ] Owner signs in using HTTPS.
- [ ] Add and test a personal provider credential.
- [ ] Verify a model and select it.
- [ ] Create multiple conversations and switch between them.
- [ ] Confirm first response chunks arrive before generation completes.
- [ ] Stop generation and confirm the UI recovers.
- [ ] Reload and confirm completed history is present.
- [ ] Confirm conversation isolation.
- [ ] Test Arabic RTL and English LTR.
- [ ] Confirm provider keys do not appear in page source, browser storage, URLs, logs or response bodies after initial form submission.
- [ ] Delete the test credential and confirm it is no longer selectable.

## E. Physical Android acceptance

- [ ] Build/install the debug APK from the exact reviewed production source SHA with the production HTTPS origin.
- [ ] Sign in using the same owner test account as Web.
- [ ] Confirm conversations and completed messages synchronize.
- [ ] Send a streamed message and observe incremental updates.
- [ ] Cancel generation.
- [ ] Switch apps during a response and return.
- [ ] Simulate network loss and restoration.
- [ ] Confirm interrupted turns are labelled and do not silently duplicate.
- [ ] Test Arabic RTL and English LTR.
- [ ] Confirm provider credentials are not persisted locally.
- [ ] Sign out and confirm the session is rejected.

Do not use a release-signed APK until signing and distribution are separately reviewed.

## F. Cross-client and concurrency

- [ ] Start a conversation on Web and open it on Android.
- [ ] Complete a turn on one client and refresh the other.
- [ ] Confirm identical ordered history.
- [ ] Submit the same request ID twice and confirm the duplicate is rejected.
- [ ] Submit two requests to one conversation and confirm the second is rejected while the first is active.
- [ ] Submit requests up to the configured per-user concurrency limit.
- [ ] Confirm requests above the limit receive a safe response.
- [ ] Disconnect during streaming and confirm partial persistence and turn finalization.

## G. Public launch decision

- [ ] No unresolved critical/high security findings remain.
- [ ] At least one provider has passed live BYOK acceptance; each provider advertised as supported has its own recorded live result.
- [ ] Mailbox verification and recovery pass.
- [ ] Web and physical Android acceptance pass.
- [ ] Cross-client history and cancellation pass.
- [ ] Backup restore and encryption-key recovery pass.
- [ ] CPU, memory, disk and concurrency limits are acceptable on Yalla.
- [ ] Fresh production preflight passes.
- [ ] Owner explicitly approves opening public registration.

Until the required gates are checked and reviewed, keep public registration closed.
