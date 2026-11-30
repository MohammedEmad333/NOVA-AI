# Operations and recovery

Check /api/health/ready, NOVA-only Compose status, disk free space, per-container RSS, CPU, rate-limit errors and database growth. Review structured request events on the API. Use /api/admin/usage for provider error distributions. A 404 for an inaccessible credential is deliberate. A missing master key stops API startup. Disable an affected provider via the admin endpoint while investigating an upstream failure. Leave unrelated containers alone.

## Back up and rehearse a restore

Run the dump against the NOVA project after approval, with appropriate local storage and an encrypted off-host destination. A database dump contains user content even though provider keys are encrypted. Protect it immediately. Store the master key in a separately controlled recovery vault. Record the revision, schema version, PostgreSQL major version, dump digest and key version.

```sh
umask 077
mkdir -p "$BACKUP_DIR"
dump=$(mktemp "$BACKUP_DIR/nova-XXXXXXXX.dump")
docker compose -p nova-ai exec -T db pg_dump -U nova -d nova -Fc > "$dump" &&
docker compose -p nova-ai exec -T db pg_restore -l < "$dump" >/dev/null &&
sha256sum "$dump"
```

On a separate host, prepare a fresh PostgreSQL 16 database named nova_restore and an isolated Redis. Never target the production database. Load the backup with an account authorized only on the restore database.

```sh
pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -d nova_restore "$dump"
psql -d nova_restore -c 'SELECT version_num FROM alembic_version'
```

Start an isolated API with the restored database and matching key. Verify user and conversation counts, login and tenant isolation. Verify decryption using a designated test account and credential with outbound inference disabled; record only pass/fail. Before any real recovery promotion invalidate restored sessions and single-use tokens, verify credential revocation state with users, and obtain a separate cutover approval. The project does not back up Redis. A backup listing alone is not a restoration test.

## Account operations

Provision the first admin by verifying the email and user ID out of band and updating only that account's role in the NOVA database. The public API cannot promote roles. Operator-triggered mail runs inside a trusted API environment using `python -m nova.mail verify <email>` or `python -m nova.mail recover <email>`. Supply SMTP credentials securely. The recipient redeems the one-use code via /api/accounts/redeem within 15 minutes. The recovery flow revokes prior sessions. Automated email delivery and UI redemption are outstanding.

## Incident containment

Revoke the affected upstream credential with its provider and delete the NOVA copy. Disable the user to revoke sessions if account access is suspect. Keep the affected time range and event IDs. Never collect raw keys or prompts in an incident issue. If a master key is compromised, isolate the API, treat every stored upstream credential as exposed and coordinate revocation. Restore only after a reviewed key recovery or re-enrollment procedure.
