import os
import pytest

from app.config import Settings
from app.ingest import IngestService
from app.repository import InMemoryRepository

# для тестів ключі задаються явно, змінні середовища не потрібні
@pytest.fixture
def settings():
    return Settings(database_url="postgresql://x", ingest_api_key="ingest-k", read_api_key="read-k",
                    retention_days=0, max_batch_size=100)

@pytest.fixture
def repo():
    return InMemoryRepository()

@pytest.fixture
def service(repo, settings):
    return IngestService(repo, settings)

@pytest.fixture
def client(settings, repo):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(settings, repo)) as c:
        yield c

INGEST = {"X-API-Key": "ingest-k"}
READ = {"X-API-Key": "read-k"}
