# BYOK and tenant isolation

The API encrypts each provider key using AES-256-GCM with a fresh 96-bit nonce. Authenticated associated data binds the owner, provider and credential ID. Retrieval applies both the session owner and credential ID before decrypting. The catalog and chat routes assemble upstream requests server-side. Inference uses the signed-in user’s credential on each attempt. Every automatic candidate is restricted to the owner and must pass the server’s provider-specific policy. Listing and update responses omit the secret. A compromised API process or Docker administrator can access keys in memory. Treat host and backup access as privileged.

Set the base64-encoded 32-byte master key outside Git and PostgreSQL. The API also supports NOVA_MASTER_KEY_FILE. Keep a separate protected recovery copy. Never replace the master key over an existing database without a verified re-encryption procedure. Recovery today requires the matching key or users re-entering their credentials. Delete old backups according to the applicable retention policy.

Argon2id protects passwords. Authentication counters are shared through Redis for both source and normalized account. Signed-in requests and inference have separate per-user limits. Redis errors fail closed. Web uses HttpOnly, Secure, SameSite=Strict cookies. Cross-origin mutations fail the origin and custom-header checks. Mobile sessions are memory-only. Request bodies have a 64 KiB limit. File uploads have no endpoint and multipart traffic is rejected. Request validation omits submitted values from errors.

The API records route templates, status and method. Credential-bearing URLs, raw headers, bodies and upstream error text are excluded. Gateway container logs are disabled because third-party diagnostics can change across versions. Do not enable request tracing, proxy debug logging or prompt-capture callbacks. Redis contains hashed keys for counters, never provider keys. PostgreSQL contains conversation text and email addresses in readable form; protect disks and database backups accordingly.

## Google account linking

The browser OAuth flow uses a 10-minute Redis state with PKCE S256. The state is single-use and bound to an HttpOnly, Secure, SameSite=None browser cookie restricted to the OAuth exchange, the active initiating NOVA session, the tenant credential and the exact public callback. The ordinary login cookie remains SameSite=Strict. Use Cloud Platform read-only for API Keys Lookup and Cloud Billing read-only for project verification.

Google posts the authorization code in a form body. The callback accepts only Google's origin, form encoding and the browser-bound one-time state. Discovery sends the API key in the documented LookupKey RPC body over TLS. Caddy must overwrite the forwarded host and follow the existing NOVA logging policy. The callback redirects immediately to a URL containing only the result code. Access tokens live in Discovery memory. The refresh token crosses the authenticated private relay and is encrypted in PostgreSQL, bound to the owner and credential with separate associated data. Key replacement, link deletion and account deletion clear the link. Google grant revocation is also available in the Google account.

## Product operator procedures

Run initial provisioning from the isolated migration-owner context. First register the intended operator email, receive its verification code, confirm a password, and verify the account identity out of band. From the reviewed checkout run:

```sh
docker compose run --rm --no-deps migrate python -m nova.operator operator@example.org
```

This CLI takes no reusable bootstrap token. Its authority is the protected database-owner credential. A permanent singleton is inserted in the same transaction as promotion and session revocation. A failed promotion rolls back the claim. Existing administrators consume the claim during migration. Restrict the database owner and Docker access to authorized operators. The API runtime role cannot claim or reset the marker or write the role column. Lost admin passwords use mailbox recovery. If mailbox access is lost, use a separately authorized, audited database-owner recovery transaction to transfer administrator responsibility to a verified replacement and revoke old sessions; preserve the singleton. Rotate the database-owner credential after any break-glass access.

For encryption key rotation, freeze application writes and stop NOVA API instances during a separately approved maintenance window. Rehearse on an isolated restore. Supply the current master key and a separate owner-readable file containing a new 32-byte base64 key. Run `python -m nova.rotate` with DATABASE_URL, NOVA_MASTER_KEY_FILE and NEXT_MASTER_KEY_FILE in the maintenance environment. Rewrap locks the credential and Google link tables and commits all ciphertext changes together. Switch the API configuration to the new key before allowing traffic. Validate decryption with an authorized test credential. Retain the old key securely with the backups that depend on it. A failed transaction preserves the prior ciphertext.
