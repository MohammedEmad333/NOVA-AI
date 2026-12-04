import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UPGRADE = ROOT / "infrastructure/docker/upgrade-existing.sh"
ROLLBACK = ROOT / "infrastructure/docker/rollback-existing.sh"


def test_existing_install_scripts_have_valid_bash_syntax():
    subprocess.run(["bash", "-n", str(UPGRADE)], check=True)
    subprocess.run(["bash", "-n", str(ROLLBACK)], check=True)


def test_upgrade_is_scoped_and_requires_verified_backup():
    source = UPGRADE.read_text()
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


def test_rollback_keeps_database_schema_and_other_projects():
    source = ROLLBACK.read_text()
    assert "--no-deps --no-build" in source
    assert "DATABASE_REVISION=$revision (not downgraded)" in source
    assert "alembic downgrade" not in source
    assert "docker compose down" not in source
    assert "docker system prune" not in source
