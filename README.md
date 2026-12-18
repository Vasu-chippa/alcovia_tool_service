# Alcovia Tool Service

A FastAPI service implementing the eight tools in the Alcovia take-home assignment. It uses the supplied synthetic JSON datasets and exposes no UI or model integration.

## Requirements and run

Python 3.12 is the verified runtime. From the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run the test suite with `python -m pytest -q`. Check code style with `python -m ruff check .` and `python -m ruff format --check .`.

## API

- `GET /health` reports service health.
- `GET /tools` lists tool descriptions and argument schemas.
- `POST /tools/{tool_name}` invokes one of the eight tools using the assignment request/response envelope.
- `POST /reset` restores the source data in memory and clears the action log. It is intentionally unauthenticated for the assignment evaluator.

## Data, privacy, and decisions

Caller access is checked against the source student, parent, and coach relationships. Student data responses use allowlists and omit contact details and internal session notes. Internal-audience FAQs are unavailable to every supported caller role because none is designated internal staff.

The source includes a duplicate session (S057), a student without a roadmap (ST015), mixed progress date formats, and a paused student (ST013). Duplicate session data is deduplicated; missing roadmaps return an empty result; inconsistent progress dates and IDs are normalized in memory; paused status does not by itself restrict access. Source datasets are not rewritten.

`meta.json` supplies the reference time. The latest FAQ policies (F017/F018) supersede earlier rescheduling/refund entries. Rescheduling requires an aware ISO datetime, 12 hours' notice, no winter-break date or student/mentor overlap, and is limited to three successful changes per student per calendar month in IST. An identical-time request is rejected without consuming the allowance.

Successful actions append to the root `actions_log.jsonl`; action state is process-local. A lock serializes actions and reset within one process, but the file log and in-memory state are not crash-safe or coordinated across multiple workers. The log is generated at runtime and ignored by Git.
