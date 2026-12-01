# NOVA AI release acceptance checklist

This checklist is an operator-run gate. It is not evidence that a provider, mailbox, device, or production host has passed. Record only timestamps, app commit, provider/model identifiers, result, latency, and sanitized error category. Never record API keys, bearer tokens, verification codes, message bodies containing personal data, or screenshots of secret fields.

## Safety rules

- Use an isolated staging deployment with disposable data and a dedicated test account.
- Keep `REGISTRATION_OPEN=0` outside the controlled registration test.
- Use only API credentials owned by the tester and authorized for use through NOVA AI.
- Enter credentials directly into the HTTPS staging client. Never paste them into chat, GitHub issues, PR comments, terminal commands, shell history, or CI variables.
- Provider model verification sends a real inference request and may incur charges or consume quota. Use a low-cost, short test prompt and confirm provider pricing/terms first.
- Do not enable all providers at once. Test one provider at a time, then disable it before moving to the next.
- Revoke or rotate temporary credentials after testing.
- Do not use production accounts or real user data.

## A. Account and mailbox acceptance

- [ ] Registration is closed by default.
- [ ] Operator enables registration only in isolated staging.
- [ ] A new account can request an email verification code.
- [ ] The real mailbox receives the message from the configured sender.
- [ ] A valid code verifies the intended account.
- [ ] Expired, malformed, reused, and wrong-purpose codes are rejected.
- [ ] Unverified accounts cannot create sessions.
- [ ] Password recovery email arrives and a valid code changes the password.
- [ ] Password recovery revokes existing sessions.
- [ ] Invalid or expired recovery codes do not change account state.
- [ ] Registration is closed again after the test.

Record: mail provider, sender-domain authentication status (SPF/DKIM/DMARC), delivery timestamp, verification result, recovery result. Do not record codes or mailbox contents.

## B. Provider acceptance (repeat independently for each provider)

Providers: Gemini, Groq, Cerebras, OpenRouter, NVIDIA, Cloudflare Workers AI, Hugging Face.

For each provider:

- [ ] Confirm the provider is enabled only in isolated staging.
- [ ] Add the tester's own credential through the staging UI.
- [ ] Confirm the secret is never shown again after save.
- [ ] Run credential discovery and verify the account is accepted.
- [ ] Confirm the returned model list belongs to this credential.
- [ ] Select one model after checking its current pricing and limits.
- [ ] Explicitly verify that model. This sends a real, potentially billable request.
- [ ] Send a short chat and receive incremental streamed chunks.
- [ ] Confirm the selected provider's own credential was used.
- [ ] Cancel a second request and confirm the upstream stream closes and partial output is labelled accurately.
- [ ] Test an invalid credential and confirm a sanitized error.
- [ ] Test a quota/rate-limit response if the provider safely offers a test path; do not deliberately exhaust a real account.
- [ ] Delete the credential and confirm the model grant disappears.
- [ ] Disable the provider after its test.

Cloudflare credentials use the documented account-ID and API-token format in the secure UI. Treat the combined value as one secret. Never put it in a URL or command line.

Record per provider: provider ID, model ID, discovery pass/fail, verification pass/fail, streamed chat pass/fail, cancellation pass/fail, sanitized error category, latency, and date. A synthetic CI mock test is not a live-provider pass.

## C. Web acceptance

Using a current desktop browser and a narrow mobile viewport:

- [ ] Register, verify email, and sign in.
- [ ] Add and test a personal provider credential.
- [ ] Verify a model and select it.
- [ ] Create multiple conversations and switch between them.
- [ ] Confirm first response chunks appear before generation completes.
- [ ] Stop generation and confirm the UI recovers.
- [ ] Reload the page and confirm completed history is present.
- [ ] Open another conversation and confirm its messages remain isolated.
- [ ] Test Arabic RTL and English LTR.
- [ ] Confirm no provider key appears in page source, browser storage, URLs, logs, or network responses other than the one-time form submission to the NOVA API.
- [ ] Delete the test credential and confirm it is no longer selectable.

## D. Physical Android acceptance

Install the unsigned debug APK from the verified CI run or build the reviewed commit on a trusted workstation.

- [ ] Confirm the installed app points to the isolated HTTPS staging origin.
- [ ] Register/sign in using the same test account as Web.
- [ ] Confirm the same conversations and completed messages appear.
- [ ] Send a streamed message and observe multiple incremental updates.
- [ ] Cancel generation.
- [ ] Switch apps during a response and return.
- [ ] Simulate network loss and restoration.
- [ ] Confirm interrupted turns are labelled and do not silently duplicate.
- [ ] Test Arabic RTL and English LTR.
- [ ] Confirm the app does not persist provider credentials locally.
- [ ] Sign out and confirm the session is rejected.

Do not use a release-signed APK until signing and distribution are separately reviewed.

## E. Cross-client and concurrency acceptance

- [ ] Start a conversation on Web and open it on Android.
- [ ] Complete a turn on one client and refresh the other.
- [ ] Confirm identical ordered history.
- [ ] Submit the same request ID twice and confirm the duplicate is rejected.
- [ ] Submit two requests to one conversation and confirm the second is rejected while the first is active.
- [ ] Submit requests in separate conversations up to the configured per-user concurrency limit.
- [ ] Confirm requests above the limit receive a safe rate/concurrency response.
- [ ] Disconnect a client during streaming and confirm partial persistence and turn finalization.
- [ ] Restart only the isolated staging API during a test and document the in-flight turn behavior.

## F. ARM64 and operational acceptance

- [ ] Run the fresh read-only Yalla preflight immediately before any deployment decision.
- [ ] Verify ARM64 image manifests for every pinned base image.
- [ ] Build on an isolated ARM64 runner, not on Yalla.
- [ ] Exercise the full stack behind a staging reverse proxy with buffering disabled.
- [ ] Verify first-byte streaming through the reverse proxy, not only directly against the API.
- [ ] Test backup and restore with a separate database.
- [ ] Prove the NOVA encryption master key can be recovered from its protected backup.
- [ ] Exercise concurrency and memory limits under representative synthetic load.
- [ ] Measure idle and peak container memory, CPU, disk growth, and response latency.
- [ ] Confirm PostgreSQL, Redis, API, and gateway are not publicly exposed.
- [ ] Review Caddy's exact proposed diff and validate it against the live configuration.
- [ ] Confirm the proposed DNS record and Cloudflare proxy mode with the owner.

The historical Yalla inventory is not a current capacity check. Do not deploy based on old measurements.

## G. Release decision

A release reviewer must confirm all of the following:

- [ ] PR #1 and PR #2 have been reviewed and merged in dependency order.
- [ ] Required CI checks pass on the final integration commit.
- [ ] No unresolved critical/high security findings remain.
- [ ] At least one provider has passed live BYOK acceptance. Each provider marketed as supported has its own recorded live result.
- [ ] Mailbox verification and recovery pass.
- [ ] Web and physical Android acceptance pass.
- [ ] Cross-client history and cancellation pass.
- [ ] ARM64 staging, restore, proxy streaming, and load tests pass.
- [ ] Fresh Yalla preflight passes.
- [ ] Owner explicitly approves the exact deployment and Caddy changes.

Until every required gate is checked and reviewed, the product is not approved for public production launch.
