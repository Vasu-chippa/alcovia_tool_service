import pytest

from app.main import repository


@pytest.mark.parametrize(
    ("caller_id", "role", "student_id"),
    [
        ("P001", "parent", "ST002"),
        ("ST001", "teen", "ST002"),
        ("C01", "coach", "ST003"),
    ],
)
def test_cross_student_access_is_forbidden(client, caller_id, role, student_id):
    response = client.post(
        "/tools/get_roadmap",
        json={"caller_id": caller_id, "role": role, "args": {"student_id": student_id}},
    )
    assert response.json()["ok"] is False
    assert response.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize("role", ["Parent", " parent ", "PARENT"])
def test_role_must_match_exact_supported_value(client, role):
    response = client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": role, "args": {}},
    )
    assert response.json()["ok"] is False
    assert response.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize("student", repository.students_by_id.values())
@pytest.mark.parametrize(
    ("role", "caller_id"),
    [
        *[("teen", student_id) for student_id in repository.students_by_id],
        *[("parent", parent_id) for parent_id in repository.parents_by_id],
        *[("coach", coach_id) for coach_id in repository.coaches_by_id],
    ],
)
def test_dataset_derived_student_read_matrix(client, student, role, caller_id):
    student_id = student["student_id"]
    allowed = False
    if role == "teen":
        allowed = caller_id == student_id
    elif role == "parent":
        allowed = student_id in repository.parents_by_id[caller_id]["student_ids"]
    else:
        allowed = student_id in repository.coaches_by_id[caller_id]["student_ids"]

    for tool in ("get_roadmap", "list_sessions", "get_progress"):
        args = {"student_id": student_id}
        response = client.post(
            f"/tools/{tool}",
            json={"caller_id": caller_id, "role": role, "args": args},
        ).json()
        assert response["ok"] is allowed
        if not allowed:
            assert response["error"]["code"] == "forbidden"
        elif tool == "get_roadmap":
            assert set(response["data"]) == {"student_id", "updated_at", "goals"}
