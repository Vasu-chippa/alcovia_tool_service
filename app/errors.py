from typing import Any


class ToolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def error_response(error: ToolError) -> dict[str, Any]:
    return {"ok": False, "error": {"code": error.code, "message": error.message}}
