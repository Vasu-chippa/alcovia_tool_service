from typing import Any

from app.errors import ToolError
from app.normalization import normalize_id
from app.repository import Repository


def validate_caller(repository: Repository, caller_id: Any, role: Any) -> str:
    normalized_role = role if isinstance(role, str) else ""
    normalized_id = normalize_id(caller_id)
    if normalized_role not in {"teen", "parent", "coach"} or normalized_id is None:
        raise ToolError("forbidden", "Caller identity or role is invalid.")
    if normalized_role == "teen" and normalized_id not in repository.students_by_id:
        raise ToolError("forbidden", "Caller identity or role does not match.")
    if normalized_role == "parent" and normalized_id not in repository.parents_by_id:
        raise ToolError("forbidden", "Caller identity or role does not match.")
    if normalized_role == "coach" and normalized_id not in repository.coaches_by_id:
        raise ToolError("forbidden", "Caller identity or role does not match.")
    return normalized_role


def authorize_student(
    repository: Repository, caller_id: Any, role: str, student_id: Any
) -> dict:
    sid = normalize_id(student_id)
    student = repository.students_by_id.get(sid) if sid else None
    if student is None:
        raise ToolError("not_found", "Student was not found.")
    cid = normalize_id(caller_id)
    allowed = False
    if role == "teen":
        allowed = cid == sid
    elif role == "parent":
        parent = repository.parents_by_id.get(cid)
        allowed = bool(parent and sid in parent["student_ids"])
    elif role == "coach":
        coach = repository.coaches_by_id.get(cid)
        allowed = bool(coach and sid in coach["student_ids"])
    if not allowed:
        raise ToolError("forbidden", "You are not authorized to access this student.")
    return student
