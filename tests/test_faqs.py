import pytest


def test_latest_public_policy_and_internal_visibility(client):
    reschedule = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"query": "how do I reschedule a session"},
        },
    ).json()
    assert reschedule["data"]["results"][0]["faq_id"] == "F017"
    refund = client.post(
        "/tools/search_faqs",
        json={"caller_id": "ST001", "role": "teen", "args": {"query": "refund policy"}},
    ).json()
    assert refund["data"]["results"][0]["faq_id"] == "F018"
    internal = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"query": "retention discount escalation SLA"},
        },
    ).json()
    assert all(
        result["faq_id"] not in {"F020", "F021"}
        for result in internal["data"]["results"]
    )


def test_reschedule_synonyms_prefer_latest_policy(client):
    response = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"query": "move a session"},
        },
    ).json()
    assert response["ok"] is True
    assert response["data"]["results"][0]["faq_id"] == "F017"


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("Can I move my mentoring appointment?", "F017"),
        ("How much notice do I need to change my session?", "F017"),
        ("How many times can I change my appointment?", "F017"),
        ("Can I postpone tomorrow's meeting?", "F017"),
        ("What happens if I cancel my enrollment?", "F018"),
        ("Can I get my money back?", "F018"),
        ("How long does mentoring last?", "F004"),
        ("Are sessions available during winter break?", "F016"),
        ("Can I temporarily pause my program?", "F011"),
    ],
)
def test_natural_language_faq_variations(client, query, expected_id):
    response = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"query": query},
        },
    ).json()
    assert response["ok"] is True
    assert response["data"]["results"]
    assert response["data"]["results"][0]["faq_id"] == expected_id
