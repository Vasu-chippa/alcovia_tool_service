import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def test_all_sample_calls():
    calls = json.loads(
        (Path(__file__).parents[1] / "data" / "sample_calls.json").read_text(
            encoding="utf-8"
        )
    )
    with TestClient(app) as client:
        for call in calls:
            response = client.post(f"/tools/{call['tool']}", json=call["request"])
            assert response.status_code == 200
            body = response.json()
            assert body["ok"] is True
