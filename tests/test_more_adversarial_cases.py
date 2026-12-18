import pytest

from app.main import repository


@pytest.mark.parametrize(
    ("caller_id", "role", "args"),
    [
        ("ST001", "teen", {}),
        ("P004", "parent", {}),
        ("C02", "coach", {"name": "aarav"}),
        ("P001", "parent", {"name": "Ishaan"}),
    ],
)
def test_authorized_student_listing_variants(client, caller_id, role, args):
    response = client.post(
        "/tools/list_students",
        json={"caller_id": caller_id, "role": role, "args": args},
    )
    assert response.json()["ok"] is True
    assert "students" in response.json()["data"]


def test_missing_roadmap_and_unknown_student(client):
    missing = client.post(
        "/tools/get_roadmap",
        json={
            "caller_id": "P015",
            "role": "parent",
            "args": {"student_id": "ST015"},
        },
    ).json()
    assert missing["ok"] is True
    assert missing["data"]["goals"] == []

    unknown = client.post(
        "/tools/get_roadmap",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"student_id": "ST999"},
        },
    )
    assert unknown.json()["error"]["code"] == "not_found"


def test_session_filters_and_utc_timestamp(client):
    all_sessions = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST007",
            "role": "teen",
            "args": {"student_id": "ST007"},
        },
    ).json()
    assert all_sessions["ok"] is True
    assert all(
        "internal_note" not in session and "mentor_id" not in session
        for session in all_sessions["data"]["sessions"]
    )

    invalid = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"student_id": "ST001", "status": "later"},
        },
    )
    assert invalid.json()["error"]["code"] == "invalid_request"


def test_progress_date_validation_and_empty_ranges(client):
    invalid = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"student_id": "ST001", "from": "2026-02-30"},
        },
    )
    assert invalid.json()["error"]["code"] == "invalid_request"

    reversed_range = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"student_id": "ST001", "from": "2026-12-20", "to": "2026-11-20"},
        },
    )
    assert reversed_range.json()["error"]["code"] == "invalid_request"

    no_entries = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"student_id": "ST001", "from": "2026-01-01", "to": "2026-01-31"},
        },
    ).json()
    assert no_entries["ok"] is True
    assert no_entries["data"]["entries"] == []


def test_faq_validation_and_internal_visibility(client):
    empty = client.post(
        "/tools/search_faqs",
        json={"caller_id": "ST001", "role": "teen", "args": {"query": "   "}},
    )
    assert empty.json()["error"]["code"] == "needs_clarification"

    wrong_type = client.post(
        "/tools/search_faqs",
        json={"caller_id": "ST001", "role": "teen", "args": {"query": 42}},
    )
    assert wrong_type.json()["error"]["code"] == "invalid_request"

    coach = client.post(
        "/tools/search_faqs",
        json={
            "caller_id": "C01",
            "role": "coach",
            "args": {"query": "retention discount"},
        },
    ).json()
    assert all(result["faq_id"] != "F020" for result in coach["data"]["results"])


@pytest.mark.parametrize(
    ("session_id", "new_datetime"),
    [
        ("S999", "2026-12-28T17:30:00+05:30"),
        ("S005", "2026-12-28T17:30:00"),
        ("S005", "2026-12-21T10:00:00+05:30"),
        ("S005", "2026-12-30T17:30:00+05:30"),
    ],
)
def test_reschedule_rejection_boundaries(client, session_id, new_datetime):
    response = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": session_id, "new_datetime": new_datetime},
        },
    )
    assert response.json()["ok"] is False


def test_identical_reschedule_is_rejected_without_consuming_allowance(client):
    response = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {
                "session_id": "S001",
                "new_datetime": "2026-12-22T12:30:00+00:00",
            },
        },
    )
    assert response.json()["error"]["code"] == "invalid_request"
    assert repository.reschedule_counts == {}


def test_student_and_mentor_overlap_rejections(client):
    student_conflict = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {
                "session_id": "S005",
                "new_datetime": "2026-12-26T18:00:00+05:30",
            },
        },
    )
    assert student_conflict.json()["error"]["code"] == "invalid_request"

    mentor_conflict = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {
                "session_id": "S005",
                "new_datetime": "2026-12-29T18:00:00+05:30",
            },
        },
    )
    assert mentor_conflict.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    ("tool", "args", "expected_code"),
    [
        (
            "escalate_to_coach",
            {"student_id": "ST009", "reason": " ", "summary": "test"},
            "needs_clarification",
        ),
        (
            "escalate_to_coach",
            {"student_id": "ST009", "reason": "x", "summary": " "},
            "needs_clarification",
        ),
        ("log_feedback", {"student_id": "ST010", "text": " "}, "needs_clarification"),
        (
            "log_feedback",
            {"student_id": "ST010", "text": "x" * 4001},
            "invalid_request",
        ),
    ],
)
def test_action_text_validation(client, tool, args, expected_code):
    caller_id = "P009" if tool == "escalate_to_coach" else "ST010"
    role = "parent" if tool == "escalate_to_coach" else "teen"
    response = client.post(
        f"/tools/{tool}",
        json={"caller_id": caller_id, "role": role, "args": args},
    )
    assert response.json()["ok"] is False
    assert response.json()["error"]["code"] == expected_code


def test_discovery_and_malformed_request_contracts(client):
    tools = client.get("/tools").json()
    assert len(tools["tools"]) == 8
    assert client.get("/health").json() == {"ok": True}

    array = client.post(
        "/tools/list_students",
        json=[],
    )
    assert array.json()["error"]["code"] == "invalid_request"

    empty_body = client.post(
        "/tools/list_students",
        content=b"",
        headers={"content-type": "application/json"},
    )
    assert empty_body.json()["error"]["code"] == "invalid_request"
