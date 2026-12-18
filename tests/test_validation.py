def test_malformed_requests_use_contract(client):
    response = client.post(
        "/tools/get_roadmap", json={"caller_id": "ST001", "role": "teen", "args": {}}
    )
    assert response.json()["ok"] is False
    assert response.json()["error"]["code"] == "needs_clarification"

    invalid_json = client.post(
        "/tools/get_roadmap", content="{", headers={"content-type": "application/json"}
    )
    assert invalid_json.json()["error"]["code"] == "invalid_request"

    unknown = client.post(
        "/tools/unknown", json={"caller_id": "ST001", "role": "teen", "args": {}}
    )
    assert unknown.json()["error"]["code"] == "invalid_request"


def test_missing_args_key_requests_clarification(client):
    response = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "ST001", "role": "teen"},
    )
    assert response.json()["error"]["code"] == "needs_clarification"


def test_empty_name_requires_clarification(client):
    response = client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": "parent", "args": {"name": "   "}},
    )
    assert response.json()["error"]["code"] == "needs_clarification"
