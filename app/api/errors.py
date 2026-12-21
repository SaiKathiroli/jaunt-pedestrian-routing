"""T08 error envelopes (architecture §4.4) and strict finite JSON responses."""

import json
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class StrictJSONResponse(JSONResponse):
    """JSON without NaN or Infinity. A non-finite value is a server bug, so it raises instead."""

    def render(self, content: Any) -> bytes:
        return json.dumps(content, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class ApiError(Exception):
    """A request failure with a stable T08 code."""

    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.status_code, self.code, self.message, self.details = status_code, code, message, details or {}

    def error_object(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}


def envelope(status_code: int, code: str, message: str, details: dict | None = None) -> StrictJSONResponse:
    return StrictJSONResponse({"error": {"code": code, "message": message, "details": details or {}}},
                              status_code=status_code)


def _field(location: tuple) -> str:
    parts = [str(p) for p in location if p != "body"]
    return ".".join(parts) if parts else "body"


async def api_error_handler(_: Request, exc: ApiError) -> StrictJSONResponse:
    return envelope(exc.status_code, exc.code, exc.message, exc.details)


async def validation_handler(_: Request, exc: RequestValidationError) -> StrictJSONResponse:
    problems = [{"field": "body" if e.get("type") == "json_invalid" else _field(tuple(e.get("loc", ()))),
                 "message": e.get("msg", "invalid value"), "type": e.get("type", "value_error")} for e in exc.errors()]
    fields = list(dict.fromkeys(p["field"] for p in problems))
    return envelope(422, "invalid_request", "The request body is invalid.", {"fields": fields, "errors": problems})


async def http_error_handler(_: Request, exc: StarletteHTTPException) -> StrictJSONResponse:
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return envelope(exc.status_code, code, str(exc.detail))


async def internal_error_handler(_: Request, __: Exception) -> StrictJSONResponse:
    return envelope(500, "internal_error", "The server could not complete the request.")
