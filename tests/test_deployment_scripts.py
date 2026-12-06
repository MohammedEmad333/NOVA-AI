from pathlib import Path
import subprocess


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
    assert "gpg --list-packets" in source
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
    assert "alembic downgrade" not in source
    assert "docker compose down" not in source
    assert "docker system prune" not in source
