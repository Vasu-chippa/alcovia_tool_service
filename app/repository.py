import copy
import json
import threading
from typing import Any

from app.config import ACTION_LOG_PATH, DATA_DIR
from app.normalization import normalize_id, parse_date, parse_datetime


class Repository:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.reschedule_counts: dict[str, int] = {}
        self.reset()

    def _load(self, name: str) -> Any:
        path = DATA_DIR / name
        if not path.is_file():
            raise RuntimeError(f"Required dataset is missing: {name}")
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        if not isinstance(value, (list, dict)):
            raise TypeError(f"Dataset has an invalid structure: {name}")
        return value

    def reset(self) -> None:
        with self.lock:
            self.students = copy.deepcopy(self._load("students.json"))
            self.parents = copy.deepcopy(self._load("parents.json"))
            self.coaches = copy.deepcopy(self._load("coaches.json"))
            self.roadmaps = copy.deepcopy(self._load("roadmaps.json"))
            self.sessions = copy.deepcopy(self._load("sessions.json"))
            self.progress = copy.deepcopy(self._load("progress_logs.json"))
            self.faqs = copy.deepcopy(self._load("faqs.json"))
            self.meta = copy.deepcopy(self._load("meta.json"))
            self._normalize()
            self.reschedule_counts = {}
            self.task_counter = 0
            self.feedback_counter = 0
            ACTION_LOG_PATH.write_text("", encoding="utf-8")

    def _normalize(self) -> None:
        self.students_by_id = {}
        seen_student_ids: set[str] = set()
        for student in self.students:
            sid = normalize_id(student.get("student_id"))
            if sid:
                if sid in seen_student_ids:
                    raise RuntimeError(
                        f"Conflicting duplicate student identifier: {sid}"
                    )
                seen_student_ids.add(sid)
                student["student_id"] = sid
                if isinstance(student.get("name"), str):
                    student["name"] = student["name"].strip()
                self.students_by_id.setdefault(sid, student)
        self.parents_by_id = {}
        seen_parent_ids: set[str] = set()
        for parent in self.parents:
            pid = normalize_id(parent.get("parent_id"))
            if pid:
                if pid in seen_parent_ids:
                    raise RuntimeError(
                        f"Conflicting duplicate parent identifier: {pid}"
                    )
                seen_parent_ids.add(pid)
                parent["parent_id"] = pid
                parent["student_ids"] = [
                    sid
                    for x in parent.get("student_ids", [])
                    if (sid := normalize_id(x))
                ]
                self.parents_by_id.setdefault(pid, parent)
        self.coaches_by_id = {}
        seen_coach_ids: set[str] = set()
        for coach in self.coaches:
            cid = normalize_id(coach.get("coach_id"))
            if cid:
                if cid in seen_coach_ids:
                    raise RuntimeError(f"Conflicting duplicate coach identifier: {cid}")
                seen_coach_ids.add(cid)
                coach["coach_id"] = cid
                coach["student_ids"] = [
                    sid
                    for x in coach.get("student_ids", [])
                    if (sid := normalize_id(x))
                ]
                self.coaches_by_id.setdefault(cid, coach)

        self.roadmaps_by_id = {}
        for roadmap in self.roadmaps:
            sid = normalize_id(roadmap.get("student_id"))
            if sid:
                roadmap["student_id"] = sid
                self.roadmaps_by_id.setdefault(sid, roadmap)

        seen_sessions: set[tuple] = set()
        seen_session_ids: set[str] = set()
        deduped_sessions = []
        for session in self.sessions:
            session_id = normalize_id(session.get("session_id"))
            sid = normalize_id(session.get("student_id"))
            if session_id:
                session["session_id"] = session_id
                if session_id in seen_session_ids:
                    earlier = next(
                        (
                            item
                            for item in deduped_sessions
                            if item.get("session_id") == session_id
                        ),
                        None,
                    )
                    if earlier is not None:
                        key = (
                            session_id,
                            sid,
                            session.get("start"),
                            session.get("mentor_id"),
                            session.get("duration_min"),
                            session.get("status"),
                        )
                        earlier_key = (
                            session_id,
                            normalize_id(earlier.get("student_id")),
                            earlier.get("start"),
                            earlier.get("mentor_id"),
                            earlier.get("duration_min"),
                            earlier.get("status"),
                        )
                        if key != earlier_key:
                            raise RuntimeError(
                                f"Conflicting duplicate session identifier: {session_id}"
                            )
            if sid:
                session["student_id"] = sid
            key = (
                session_id,
                sid,
                session.get("start"),
                session.get("mentor_id"),
                session.get("duration_min"),
                session.get("status"),
            )
            if key not in seen_sessions:
                seen_sessions.add(key)
                deduped_sessions.append(session)
                if session_id:
                    seen_session_ids.add(session_id)
        self.sessions = deduped_sessions
        self.sessions_by_id = {}
        for session in self.sessions:
            if session.get("session_id"):
                self.sessions_by_id.setdefault(session["session_id"], session)

        self.progress_by_id: dict[str, list] = {}
        for entry in self.progress:
            sid = normalize_id(entry.get("student_id"))
            if sid:
                entry["student_id"] = sid
                normalized_date = parse_date(entry.get("date"))
                entry["_normalized_date"] = (
                    normalized_date.isoformat() if normalized_date else None
                )
                self.progress_by_id.setdefault(sid, []).append(entry)

        self.now = parse_datetime(self.meta.get("now"))
        if self.now is None:
            raise RuntimeError(
                "data/meta.json contains an invalid fixed reference time"
            )

    def append_action(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        with ACTION_LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
