import pytest
from fastapi.testclient import TestClient

from app.main import app, repository


@pytest.fixture(autouse=True)
def clean_state():
    repository.reset()
    yield
    repository.reset()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
