from app.config import ACTION_LOG_PATH


def test_actions_logged_and_reset(client):
    escalation = client.post(
        "/tools/escalate_to_coach",
        json={
            "caller_id": "P009",
            "role": "parent",
            "args": {
                "student_id": "ST009",
                "reason": "mentor_change",
                "summary": "Prefer weekday evenings",
            },
        },
    )
    assert escalation.json()["ok"] is True
    feedback = client.post(
        "/tools/log_feedback",
        json={
            "caller_id": "ST010",
            "role": "teen",
            "args": {"student_id": "ST010", "text": "The workshop was too fast."},
        },
    )
    assert feedback.json()["ok"] is True
    lines = ACTION_LOG_PATH.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2

    reset = client.post("/reset")
    assert reset.json()["ok"] is True
    assert ACTION_LOG_PATH.read_text(encoding="utf-8") == ""
