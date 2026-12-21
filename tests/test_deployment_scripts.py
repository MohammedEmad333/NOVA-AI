import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / "infrastructure/docker/backup-existing.sh"
UPGRADE = ROOT / "infrastructure/docker/upgrade-existing.sh"
ROLLBACK = ROOT / "infrastructure/docker/rollback-existing.sh"


def test_existing_install_scripts_have_valid_bash_syntax():
    for script in (BACKUP, UPGRADE, ROLLBACK):
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_backup_is_fresh_encrypted_and_validated():
    source = BACKUP.read_text()
    assert "pg_dump -U nova -d nova -Fc" in source
    assert "pg_dumpall -U nova --globals-only" in source
    assert "docker exec -i \"$DB_CONTAINER\" pg_restore --list <" in source
    assert "--cipher-algo AES256" in source
    assert "--decrypt" in source
    assert "BACKUP_VERIFY=PASS" in source
    assert "docker compose down" not in source
    assert "docker volume rm" not in source


def test_upgrade_requires_fresh_offhost_verified_backup_and_is_scoped():
    source = UPGRADE.read_text()
    assert "NOVA_BACKUP_FILE" in source
    assert "NOVA_BACKUP_SHA256" in source
    assert "backup_age >= 0 && backup_age <= 86400" in source
    assert "BACKUP VERIFIED OFF-HOST" in source
    assert "sha256sum --check" in source
    assert "gpg --batch --pinentry-mode cancel --list-packets" in source
    assert "^:symkey enc packet:" in source
    assert "gpg --batch --yes --pinentry-mode loopback --passphrase-fd 0 --decrypt" in source
    assert "pg_restore --list <" in source
    assert "cmp -s" in source
    assert "MIGRATE_IMAGE=%s" in source
    assert "alembic upgrade head" in source
    assert "--no-deps --no-build" in source
    assert "config --services" in source
    assert "nova-ai_pgdata" in source
    assert "assert_same_container nova-ai-db-1" in source
    assert "assert_same_container nova-ai-redis-1" in source
    assert "assert_same_container nova-ai-ingress-1" in source
    assert "assert_same_container caddy" in source
    for forbidden in ("docker compose down", "docker system prune", "docker volume rm", "preflight.sh"):
        assert forbidden not in source


def test_rollback_keeps_database_schema_and_restores_service_specific_tags():
    source = ROLLBACK.read_text()
    assert "--no-deps --no-build" in source
    assert "DATABASE_REVISION=$revision (not downgraded)" in source
    assert "NOVA_DISCOVERY_IMAGE_TAG" in source
    assert "NOVA_MAIL_IMAGE_TAG" in source
    assert "MIGRATE_IMAGE" in source
    assert "ghcr[.]io" in source
    assert "alembic downgrade" not in source
    assert "docker compose down" not in source
    assert "docker system prune" not in source


def test_rollback_requires_the_recorded_previous_database_revision():
    upgrade = (ROOT / "infrastructure/docker/upgrade-existing.sh").read_text()
    source = ROLLBACK.read_text()
    assert "printf 'PREVIOUS_DB_REVISION=%s\\n' \"$db_revision\"" in upgrade
    assert 'echo "DATABASE_REVISION=0007"' in upgrade
    assert '[[ "$revision" == "$PREVIOUS_DB_REVISION" ]]' in source


def test_env_update_helper_is_atomic_and_preserves_existing_values(tmp_path):
    helper = ROOT / "infrastructure/docker/update-env-values.py"
    env_file = tmp_path / ".env"
    env_file.write_text("A=old\nKEEP=value\n", encoding="utf-8")
    env_file.chmod(0o600)

    subprocess.run(
        ["python3", str(helper), str(env_file), "A=new", "B=added"],
        check=True,
    )

    assert env_file.read_text(encoding="utf-8") == "A=new\nKEEP=value\nB=added\n"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert env_file.stat().st_uid == os.getuid()


def test_env_update_helper_rejects_duplicate_keys_without_partial_write(tmp_path):
    helper = ROOT / "infrastructure/docker/update-env-values.py"
    env_file = tmp_path / ".env"
    original = "A=first\nA=second\n"
    env_file.write_text(original, encoding="utf-8")

    result = subprocess.run(
        ["python3", str(helper), str(env_file), "A=updated"],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "duplicate existing environment key" in result.stderr
    assert env_file.read_text(encoding="utf-8") == original


def test_ingress_forwards_public_host_for_google_callback():
    # Without it the Google OAuth callback fails with google_cloud_redirect_invalid
    # behind a Cloudflare Tunnel, which does not add X-Forwarded-Host.
    source = (ROOT / "infrastructure/ingress/nginx.conf").read_text()
    assert "proxy_set_header X-Forwarded-Host $host;" in source
