def test_session_series_and_conflicts(client):
    body = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"student_id": "ST014", "status": "upcoming"},
        },
    ).json()
    assert body["ok"] is True
    assert body["data"]["sessions"][0]["session_id"] == "S067"

    reschedule = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"},
        },
    )
    assert reschedule.json()["ok"] is True
    listed = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"student_id": "ST014", "status": "upcoming"},
        },
    ).json()
    rescheduled = next(
        session
        for session in listed["data"]["sessions"]
        if session["session_id"] == "S005"
    )
    assert rescheduled["start"] == "2026-12-28T17:30:00+05:30"


def test_completed_and_cancelled_sessions_cannot_be_rescheduled(client):
    completed = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P001",
            "role": "parent",
            "args": {"session_id": "S013", "new_datetime": "2026-12-28T17:30:00+05:30"},
        },
    )
    assert completed.json()["error"]["code"] == "invalid_request"
    cancelled = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P005",
            "role": "parent",
            "args": {"session_id": "S009", "new_datetime": "2026-12-28T17:30:00+05:30"},
        },
    )
    assert cancelled.json()["error"]["code"] == "invalid_request"


def test_exact_reference_time_is_past(client):
    from app.main import repository

    session = repository.sessions_by_id["S001"]
    session["start"] = "2026-12-21T10:00:00+05:30"
    past = client.post(
        "/tools/list_sessions",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"student_id": "ST001", "status": "past"},
        },
    ).json()
    assert any(item["session_id"] == "S001" for item in past["data"]["sessions"])

    rejected = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {
                "session_id": "S001",
                "new_datetime": "2026-12-28T17:30:00+05:30",
            },
        },
    )
    assert rejected.json()["error"]["code"] == "invalid_request"
