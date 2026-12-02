from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from nova.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("REGISTRATION_OPEN", "1")
    with TestClient(
        app,
        client=(str(uuid4()), 1234),
        base_url="https://testserver",
        headers={"X-Nova-Request": "1"},
    ) as c:
        yield c
