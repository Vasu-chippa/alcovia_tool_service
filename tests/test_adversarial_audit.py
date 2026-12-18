import threading

from app.config import ACTION_LOG_PATH
from app.main import repository


def test_leading_name_whitespace_is_removed(client):
    response = client.post(
        "/tools/list_students",
        json={"caller_id": "C02", "role": "coach", "args": {"name": "aarav"}},
    ).json()
    khanna = next(
        student
        for student in response["data"]["students"]
        if student["student_id"] == "ST011"
    )
    assert khanna["name"] == "aarav khanna"


def test_mixed_progress_dates_and_lowercase_id_are_normalized(client):
    response = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P002",
            "role": "parent",
            "args": {"student_id": "ST002"},
        },
    ).json()
    by_id = {entry["log_id"]: entry for entry in response["data"]["entries"]}
    assert by_id["L006"]["date"] == "2026-12-17"

    aarav = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "P003",
            "role": "parent",
            "args": {"student_id": "ST003"},
        },
    ).json()
    assert "L010" in {entry["log_id"] for entry in aarav["data"]["entries"]}


def test_logging_failure_does_not_reschedule_or_claim_success(client, monkeypatch):
    original_start = repository.sessions_by_id["S005"]["start"]

    def fail_log(_record):
        raise OSError("simulated audit log failure")

    monkeypatch.setattr(repository, "append_action", fail_log)
    response = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {
                "session_id": "S005",
                "new_datetime": "2026-12-28T17:30:00+05:30",
            },
        },
    )
    assert response.json()["ok"] is False
    assert repository.sessions_by_id["S005"]["start"] == original_start


def test_monthly_reschedule_limit_rejects_fourth_successful_action(client):
    proposed = [
        "2026-12-22T17:30:00+05:30",
        "2026-12-23T17:30:00+05:30",
        "2026-12-24T17:30:00+05:30",
        "2026-12-25T17:30:00+05:30",
    ]
    results = []
    for new_datetime in proposed:
        results.append(
            client.post(
                "/tools/reschedule_session",
                json={
                    "caller_id": "P001",
                    "role": "parent",
                    "args": {"session_id": "S001", "new_datetime": new_datetime},
                },
            ).json()
        )
    assert sum(result["ok"] is True for result in results) == 3
    assert results[-1]["error"]["code"] == "invalid_request"


def test_concurrent_reschedules_cannot_both_claim_same_slot(client):
    start = threading.Barrier(2)
    results = []

    def reschedule(session_id):
        start.wait()
        results.append(
            client.post(
                "/tools/reschedule_session",
                json={
                    "caller_id": "P014",
                    "role": "parent",
                    "args": {
                        "session_id": session_id,
                        "new_datetime": "2026-12-27T18:00:00+05:30",
                    },
                },
            ).json()
        )

    threads = [
        threading.Thread(target=reschedule, args=("S005",)),
        threading.Thread(target=reschedule, args=("S067",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(result["ok"] is True for result in results) == 1


def test_reset_concurrent_action_keeps_state_consistent(client):
    reset_done = threading.Event()

    def reset():
        reset_done.set()
        client.post("/reset")

    thread = threading.Thread(target=reset)
    thread.start()
    reset_done.wait()
    response = client.post(
        "/tools/escalate_to_coach",
        json={
            "caller_id": "P009",
            "role": "parent",
            "args": {
                "student_id": "ST009",
                "reason": "mentor_change",
                "summary": "test",
            },
        },
    )
    thread.join()
    assert response.json()["ok"] is True

    reset = client.post("/reset").json()
    assert reset["ok"] is True
    assert ACTION_LOG_PATH.read_text(encoding="utf-8") == ""
