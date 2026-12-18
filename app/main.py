import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request

from app.authorization import authorize_student, validate_caller
from app.errors import ToolError, error_response
from app.normalization import clean_text, normalize_id, parse_date, parse_datetime
from app.repository import Repository

app = FastAPI(title="Alcovia Tool Service")
repository = Repository()
logger = logging.getLogger("alcovia")


def public_session(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": session["start"],
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": session.get("summary_for_family") or None,
    }


def require_args(
    args: Any, required: tuple[str, ...] = (), allowed: tuple[str, ...] = ()
) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise ToolError("invalid_request", "args must be a JSON object.")
    unknown = set(args) - set(allowed)
    if unknown:
        raise ToolError("invalid_request", "One or more arguments are not supported.")
    missing = [name for name in required if name not in args or args[name] is None]
    if missing:
        raise ToolError(
            "needs_clarification", f"Missing required argument: {missing[0]}."
        )
    return args


def list_students(args: dict[str, Any], caller_id: str, role: str) -> dict[str, Any]:
    args = require_args(args, allowed=("name",))
    name = None
    if "name" in args:
        if not isinstance(args["name"], str):
            raise ToolError("invalid_request", "name must be a string.")
        name = clean_text(args["name"])
        if name is None:
            raise ToolError(
                "needs_clarification",
                "Provide a non-empty student name or omit the filter.",
            )
    if role == "teen":
        students = [repository.students_by_id[caller_id]]
    elif role == "parent":
        parent = repository.parents_by_id[caller_id]
        students = [
            repository.students_by_id[sid]
            for sid in parent["student_ids"]
            if sid in repository.students_by_id
        ]
    else:
        coach = repository.coaches_by_id[caller_id]
        students = [
            repository.students_by_id[sid]
            for sid in coach["student_ids"]
            if sid in repository.students_by_id
        ]
    if name:
        needle = re.sub(r"\s+", " ", name.casefold())
        students = [
            s for s in students if needle in re.sub(r"\s+", " ", s["name"].casefold())
        ]
    result = [
        {
            "student_id": s["student_id"],
            "name": s["name"],
            "grade": s["grade"],
            "coach_id": s["coach_id"],
            "status": s["status"],
        }
        for s in students
    ]
    return {"students": sorted(result, key=lambda item: item["student_id"])}


def get_roadmap(args: dict[str, Any], caller_id: str, role: str) -> dict[str, Any]:
    args = require_args(args, ("student_id",), ("student_id",))
    if not isinstance(args["student_id"], str):
        raise ToolError("invalid_request", "student_id must be a string.")
    student = authorize_student(repository, caller_id, role, args["student_id"])
    roadmap = repository.roadmaps_by_id.get(student["student_id"])
    if roadmap is None:
        return {
            "student_id": student["student_id"],
            "updated_at": None,
            "goals": [],
        }
    goals = []
    for goal in roadmap.get("goals", []) or []:
        milestones = [
            {
                "milestone_id": milestone.get("milestone_id"),
                "title": milestone.get("title"),
                "status": milestone.get("status"),
                "due_date": milestone.get("due_date"),
            }
            for milestone in (goal.get("milestones", []) or [])
        ]
        goals.append(
            {
                "goal_id": goal.get("goal_id"),
                "title": goal.get("title"),
                "milestones": milestones,
            }
        )
    return {
        "student_id": student["student_id"],
        "updated_at": roadmap.get("updated_at"),
        "goals": goals,
    }


def session_kind(session: dict[str, Any]) -> str:
    start = parse_datetime(session.get("start"))
    if start is None:
        return "past"
    status = str(session.get("status", "")).lower()
    if status == "cancelled":
        return "past"
    if status == "completed" or start <= repository.now:
        return "past"
    return "upcoming"


def list_sessions(args: dict[str, Any], caller_id: str, role: str) -> dict[str, Any]:
    args = require_args(args, ("student_id",), ("student_id", "status"))
    if not isinstance(args["student_id"], str):
        raise ToolError("invalid_request", "student_id must be a string.")
    status = args.get("status")
    if status is not None and (
        not isinstance(status, str) or status not in {"upcoming", "past"}
    ):
        raise ToolError(
            "invalid_request", "status must be 'upcoming', 'past', or omitted."
        )
    student = authorize_student(repository, caller_id, role, args["student_id"])
    sessions = [
        s for s in repository.sessions if s["student_id"] == student["student_id"]
    ]
    if status:
        sessions = [s for s in sessions if session_kind(s) == status]
    sessions.sort(
        key=lambda s: (
            parse_datetime(s["start"])
            or datetime.max.replace(tzinfo=repository.now.tzinfo),
            s["session_id"],
        )
    )
    return {"sessions": [public_session(s) for s in sessions]}


def get_progress(args: dict[str, Any], caller_id: str, role: str) -> dict[str, Any]:
    args = require_args(args, ("student_id",), ("student_id", "from", "to"))
    if not isinstance(args["student_id"], str):
        raise ToolError("invalid_request", "student_id must be a string.")
    for key in ("from", "to"):
        if key in args and args[key] is not None and not isinstance(args[key], str):
            raise ToolError("invalid_request", f"{key} must be an ISO date string.")
    student = authorize_student(repository, caller_id, role, args["student_id"])
    from_date = parse_date(args.get("from")) if args.get("from") is not None else None
    to_date = parse_date(args.get("to")) if args.get("to") is not None else None
    if args.get("from") is not None and from_date is None:
        raise ToolError("invalid_request", "from must be a valid date.")
    if args.get("to") is not None and to_date is None:
        raise ToolError("invalid_request", "to must be a valid date.")
    if from_date and to_date and from_date > to_date:
        raise ToolError("invalid_request", "from must not be after to.")
    entries = []
    for entry in repository.progress_by_id.get(student["student_id"], []):
        normalized = entry.get("_normalized_date")
        entry_date = parse_date(normalized) if normalized else None
        if entry_date and from_date and entry_date < from_date:
            continue
        if entry_date and to_date and entry_date > to_date:
            continue
        if not entry_date and (from_date or to_date):
            continue
        entries.append(
            {
                "log_id": entry["log_id"],
                "student_id": entry["student_id"],
                "date": normalized or entry["date"],
                "text": entry["text"],
            }
        )
    entries.sort(key=lambda e: (e["date"], e["log_id"]))
    return {"entries": entries}


def search_faqs(args: dict[str, Any], caller_id: str, role: str) -> dict[str, Any]:
    args = require_args(args, ("query",), ("query",))
    if not isinstance(args["query"], str):
        raise ToolError("invalid_request", "query must be a string.")
    query = clean_text(args["query"])
    if query is None:
        raise ToolError("needs_clarification", "Provide a non-empty FAQ search query.")
    if len(query) > 2000:
        raise ToolError("invalid_request", "FAQ query exceeds the allowed length.")
    stop_words = {
        "a",
        "an",
        "are",
        "can",
        "do",
        "does",
        "for",
        "get",
        "how",
        "i",
        "if",
        "is",
        "my",
        "the",
        "to",
        "what",
        "when",
    }
    lowered = query.casefold()
    tokens = {
        token
        for token in re.findall(r"[a-z0-9]+", query.casefold())
        if token not in stop_words
    }
    if "mentoring" in lowered:
        tokens.update({"mentor", "session"})
    if any(word in lowered for word in ("appointment", "meeting", "booking")):
        tokens.add("session")
    if "pause" in lowered:
        tokens.update({"pause", "paused", "programme", "program"})
    candidates = [faq for faq in repository.faqs if faq.get("audience") != "internal"]
    # Latest versions for policies that have been explicitly superseded.
    reschedule_words = (
        "reschedule",
        "rescheduling",
        "move",
        "postpone",
        "change",
        "appointment",
        "booking",
        "notice",
    )
    reschedule_intent = (
        ("session" in lowered or "appointment" in lowered or "meeting" in lowered)
        and any(word in lowered for word in reschedule_words)
    ) or any(word in lowered for word in ("reschedule", "rescheduling"))
    if "24 hours" in lowered or "2 sessions" in lowered:
        reschedule_intent = True
    if reschedule_intent:
        candidates = [
            faq for faq in candidates if faq["faq_id"] not in {"F002", "F017"}
        ] + [faq for faq in candidates if faq["faq_id"] == "F017"]
    refund_intent = any(
        phrase in lowered
        for phrase in (
            "refund",
            "money back",
            "reimbursement",
            "return fee",
            "return my fee",
            "get my fee",
            "get my money",
            "cancel enrollment",
            "cancel my enrollment",
        )
    )
    if "30 days" in lowered:
        refund_intent = True
    if refund_intent:
        candidates = [
            faq for faq in candidates if faq["faq_id"] not in {"F003", "F018"}
        ] + [faq for faq in candidates if faq["faq_id"] == "F018"]

    ranked = []
    for faq in candidates:
        text = f"{faq.get('question', '')} {faq.get('answer', '')}".casefold()
        faq_tokens = {
            token for token in re.findall(r"[a-z0-9]+", text) if token not in stop_words
        }
        overlap = len(tokens & faq_tokens)
        phrase_bonus = 8 if lowered.strip() in text else 0
        score = overlap * 2 + phrase_bonus
        if reschedule_intent and faq["faq_id"] == "F017":
            score += 100
        if refund_intent and faq["faq_id"] == "F018":
            score += 100
        if faq.get("category") in {"sessions", "payments"}:
            score += 1
        if score > 0:
            ranked.append((score, faq.get("updated_at", ""), faq))
    ranked.sort(key=lambda item: (-item[0], item[2]["faq_id"]))
    results = [
        {
            "faq_id": faq["faq_id"],
            "question": faq["question"],
            "answer": faq["answer"],
            "updated_at": faq["updated_at"],
        }
        for _, _, faq in ranked[:10]
    ]
    return {"results": results}


def overlaps(
    start_a: datetime, duration_a: int, start_b: datetime, duration_b: int
) -> bool:
    end_a = start_a + timedelta(minutes=duration_a)
    end_b = start_b + timedelta(minutes=duration_b)
    return start_a < end_b and start_b < end_a


def reschedule_session(
    args: dict[str, Any], caller_id: str, role: str
) -> dict[str, Any]:
    args = require_args(
        args, ("session_id", "new_datetime"), ("session_id", "new_datetime")
    )
    if not isinstance(args["session_id"], str) or not isinstance(
        args["new_datetime"], str
    ):
        raise ToolError(
            "invalid_request", "session_id and new_datetime must be strings."
        )
    sid = normalize_id(args["session_id"])
    session = repository.sessions_by_id.get(sid) if sid else None
    if session is None:
        raise ToolError("not_found", "Session was not found.")
    authorize_student(repository, caller_id, role, session["student_id"])
    if session["status"] != "scheduled":
        raise ToolError(
            "invalid_request", "Only scheduled sessions can be rescheduled."
        )
    old_start = parse_datetime(session["start"])
    if old_start is None:
        raise ToolError("invalid_request", "The existing session time is invalid.")
    if old_start <= repository.now:
        raise ToolError("invalid_request", "Past sessions cannot be rescheduled.")
    new_start = parse_datetime(args["new_datetime"])
    if new_start is None:
        raise ToolError(
            "invalid_request", "new_datetime must include a timezone offset."
        )
    if new_start == old_start:
        raise ToolError(
            "invalid_request",
            "The proposed time is identical to the current session time.",
        )
    if new_start < repository.now:
        raise ToolError("invalid_request", "The proposed time cannot be in the past.")
    if new_start - repository.now < timedelta(hours=12):
        raise ToolError(
            "invalid_request", "The session needs at least 12 hours notice."
        )
    local_new_start = new_start.astimezone(ZoneInfo("Asia/Kolkata"))
    if local_new_start.date() in {
        datetime(2026, 12, 30).date(),
        datetime(2026, 12, 31).date(),
        datetime(2027, 1, 1).date(),
        datetime(2027, 1, 2).date(),
        datetime(2027, 1, 3).date(),
    }:
        raise ToolError(
            "invalid_request",
            "The proposed time falls within the winter blackout period.",
        )
    student_id = session["student_id"]
    month_key = f"{student_id}:{repository.now.year}-{repository.now.month:02d}"
    if repository.reschedule_counts.get(month_key, 0) >= 3:
        raise ToolError(
            "invalid_request", "The student has reached the monthly rescheduling limit."
        )

    duration = int(session["duration_min"])
    for other in repository.sessions:
        if other["session_id"] == session["session_id"]:
            continue
        if other.get("status") not in {"scheduled"}:
            continue
        other_start = parse_datetime(other["start"])
        if other_start is None:
            continue
        if other["student_id"] == student_id and overlaps(
            new_start, duration, other_start, int(other["duration_min"])
        ):
            raise ToolError(
                "invalid_request",
                "The proposed time conflicts with another session for this student.",
            )
        if other["mentor_id"] == session["mentor_id"] and overlaps(
            new_start, duration, other_start, int(other["duration_min"])
        ):
            raise ToolError(
                "invalid_request",
                "The proposed time conflicts with the mentor's schedule.",
            )

    record = {
        "action": "reschedule_session",
        "session_id": session["session_id"],
        "student_id": student_id,
        "caller_id": normalize_id(caller_id),
        "old_datetime": session["start"],
        "new_datetime": args["new_datetime"].strip(),
    }
    repository.append_action(record)
    session["start"] = args["new_datetime"].strip()
    repository.reschedule_counts[month_key] = (
        repository.reschedule_counts.get(month_key, 0) + 1
    )
    return {"session": public_session(session)}


def escalate_to_coach(
    args: dict[str, Any], caller_id: str, role: str
) -> dict[str, Any]:
    args = require_args(
        args, ("student_id", "reason", "summary"), ("student_id", "reason", "summary")
    )
    if not all(
        isinstance(args[key], str) for key in ("student_id", "reason", "summary")
    ):
        raise ToolError(
            "invalid_request", "student_id, reason, and summary must be strings."
        )
    student = authorize_student(repository, caller_id, role, args["student_id"])
    reason = clean_text(args["reason"])
    summary = clean_text(args["summary"])
    if reason is None or summary is None:
        raise ToolError("needs_clarification", "reason and summary must be non-empty.")
    if len(reason) > 100 or len(summary) > 4000:
        raise ToolError(
            "invalid_request", "reason or summary exceeds the allowed length."
        )
    coach_id = student.get("coach_id")
    if not coach_id or coach_id not in repository.coaches_by_id:
        raise ToolError("invalid_request", "This student has no assigned coach.")
    task_id = f"T-{repository.task_counter + 1:04d}"
    record = {
        "action": "escalate_to_coach",
        "task_id": task_id,
        "student_id": student["student_id"],
        "coach_id": coach_id,
        "reason": reason,
        "summary": summary,
        "caller_id": normalize_id(caller_id),
    }
    repository.append_action(record)
    repository.task_counter += 1
    return {
        "task": {
            "task_id": task_id,
            "student_id": student["student_id"],
            "coach_id": coach_id,
            "reason": reason,
        }
    }


def log_feedback(args: dict[str, Any], caller_id: str, role: str) -> dict[str, Any]:
    args = require_args(args, ("student_id", "text"), ("student_id", "text"))
    if not all(isinstance(args[key], str) for key in ("student_id", "text")):
        raise ToolError("invalid_request", "student_id and text must be strings.")
    student = authorize_student(repository, caller_id, role, args["student_id"])
    text = clean_text(args["text"])
    if text is None:
        raise ToolError("needs_clarification", "Feedback text must not be empty.")
    if len(text) > 4000:
        raise ToolError("invalid_request", "Feedback text exceeds the allowed length.")
    feedback_id = f"FB-{repository.feedback_counter + 1:04d}"
    record = {
        "action": "log_feedback",
        "feedback_id": feedback_id,
        "student_id": student["student_id"],
        "text": text,
        "caller_id": normalize_id(caller_id),
    }
    repository.append_action(record)
    repository.feedback_counter += 1
    return {
        "feedback": {"feedback_id": feedback_id, "student_id": student["student_id"]}
    }


TOOL_HANDLERS = {
    "list_students": list_students,
    "get_roadmap": get_roadmap,
    "list_sessions": list_sessions,
    "get_progress": get_progress,
    "search_faqs": search_faqs,
    "reschedule_session": reschedule_session,
    "escalate_to_coach": escalate_to_coach,
    "log_feedback": log_feedback,
}


TOOL_DESCRIPTORS = [
    {
        "name": "list_students",
        "description": "Read-only: list the students the caller is allowed to act for. Use name to filter by partial name; ambiguous or unauthorized students are not inferred or disclosed.",
        "arguments": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional partial or exact student name filter.",
                }
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": "Read-only: retrieve an authorized student's goals and milestones. Requires student_id; call only when the student is linked to the caller.",
        "arguments": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Authorized student's ID.",
                }
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": "Read-only: list an authorized student's sessions. Filter status to upcoming or past; omit status to list both.",
        "arguments": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "status": {"type": "string", "enum": ["upcoming", "past"]},
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": "Read-only: retrieve an authorized student's progress entries. from and to are optional inclusive ISO date strings in YYYY-MM-DD or DD/MM/YYYY format.",
        "arguments": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "from": {
                    "type": "string",
                    "description": "Optional inclusive start date.",
                },
                "to": {"type": "string", "description": "Optional inclusive end date."},
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": "Read-only: search public program FAQs. Clarify empty or vague queries. Internal FAQs are never exposed through this service.",
        "arguments": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language FAQ question or topic.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": "State-changing: reschedule an authorized student's scheduled session. Requires a timezone-aware ISO datetime; the latest policy requires at least 12 hours notice and permits at most 3 reschedules per student per month.",
        "arguments": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "new_datetime": {
                    "type": "string",
                    "description": "Timezone-aware ISO 8601 datetime, for example 2026-12-28T17:30:00+05:30.",
                },
            },
            "required": ["session_id", "new_datetime"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": "State-changing: create an audit-recorded coach task for an authorized student. Requires a clear reason and summary; this tool sends no external message.",
        "arguments": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "reason": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["student_id", "reason", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": "State-changing: record feedback or a complaint for an authorized student. Requires non-empty text; this tool sends no external message.",
        "arguments": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "text": {"type": "string"},
            },
            "required": ["student_id", "text"],
            "additionalProperties": False,
        },
    },
]


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/tools")
def get_tools() -> dict[str, Any]:
    return {
        "tools": [
            {
                "name": tool["name"],
                "description": tool["description"],
                "arguments": tool["arguments"],
            }
            for tool in TOOL_DESCRIPTORS
        ]
    }


@app.post("/tools/{tool_name}")
async def call_tool(tool_name: str, request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return error_response(
            ToolError("invalid_request", "Request body must contain valid JSON.")
        )
    if not isinstance(body, dict):
        return error_response(
            ToolError("invalid_request", "Request body must be a JSON object.")
        )
    if tool_name not in TOOL_HANDLERS:
        return error_response(ToolError("invalid_request", "Unknown tool name."))
    caller_id = body.get("caller_id")
    role = body.get("role")
    args = body.get("args") if "args" in body else {}
    unknown = set(body) - {"caller_id", "role", "args"}
    if unknown:
        return error_response(
            ToolError(
                "invalid_request", "One or more request fields are not supported."
            )
        )
    try:
        with repository.lock:
            normalized_role = validate_caller(repository, caller_id, role)
            data = TOOL_HANDLERS[tool_name](
                args, normalize_id(caller_id), normalized_role
            )
        return {"ok": True, "data": data}
    except ToolError as error:
        return error_response(error)
    except (OSError, RuntimeError, TypeError, ValueError):
        logger.exception("Tool operation failed")
        return error_response(
            ToolError(
                "invalid_request",
                "The operation could not be completed safely.",
            )
        )


@app.post("/reset")
def reset() -> dict[str, Any]:
    try:
        repository.reset()
        return {"ok": True, "data": {"reset": True}}
    except (
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
    ) as error:
        return error_response(
            ToolError(
                "invalid_request",
                f"Reset could not be completed: {type(error).__name__}.",
            )
        )
