"""Error envelope (decision S8): {"error": {"code", "message", "request_id"[, "details"]}}.

Messages are fixed strings per code. Input values, exception messages and bodies never reach a response or a log.

Unhandled exceptions: Starlette's ServerErrorMiddleware sends the 500 envelope (through the `Exception` handler)
and then re-raises, so the ASGI server would log the message and the traceback. `install_error_handlers` therefore
wraps the whole middleware stack in `LastResort`, which logs the exception type name and the request id only, sends
the 500 envelope if nothing was sent yet, and never re-raises.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from footnote.types import ERROR_ALT_STATUS, ERROR_HTTP_STATUS, ErrorCode

log = logging.getLogger("footnote.api")

MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.VALIDATION_ERROR: "The request is not valid.",
    ErrorCode.FORBIDDEN: "This request is not allowed.",
    ErrorCode.NOT_FOUND: "Not found.",
    ErrorCode.NO_DOCUMENTS: "The session has no documents to answer from.",
    ErrorCode.COMPACTION_IN_PROGRESS: "The conversation is being compacted, try again shortly.",
    ErrorCode.TURN_CAP_REACHED: "This session reached its turn limit.",
    ErrorCode.SESSION_DELETING: "This session is being deleted.",
    ErrorCode.FILE_TOO_LARGE: "The file or request body is too large.",
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: "Only PDF files are supported.",
    ErrorCode.WINDOW_OVERFLOW: "The message does not fit the model window.",
    ErrorCode.INTERNAL_ERROR: "Something went wrong on the server.",
    ErrorCode.PROVIDER_UNAVAILABLE: "The selected model provider is not available.",
    ErrorCode.MODEL_UNAVAILABLE: "The selected model is not available.",
}


class ApiError(Exception):
    """Raise from a route. Status defaults to ERROR_HTTP_STATUS; only the documented alternate is allowed."""

    def __init__(self, code: ErrorCode, *, status: int | None = None, message: str | None = None) -> None:
        default = ERROR_HTTP_STATUS[code]
        if status is not None and status not in (default, ERROR_ALT_STATUS.get(code)):
            raise ValueError("status not allowed for this error code")
        super().__init__(code.value)
        self.code = code
        self.status = status or default
        self.message = message or MESSAGES[code]
        self.details: list[dict[str, Any]] | None = None


def envelope(
    code: ErrorCode, request_id: str, message: str | None = None, details: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "code": code.value,
        "message": message or MESSAGES[code],
        "request_id": request_id,
    }
    if details:
        body["details"] = details
    return {"error": body}


def request_id_of(request: Request) -> str:
    return getattr(request.state, "request_id", "") or ""


def _resp(request: Request, status: int, code: ErrorCode, **kw: Any) -> JSONResponse:
    rid = request_id_of(request)
    return JSONResponse(envelope(code, rid, **kw), status_code=status, headers={"X-Request-Id": rid})


class LastResort:
    """Outermost ASGI layer (outside ServerErrorMiddleware): no exception leaves the app.

    Logs `unhandled exception: <TypeName> request_id=<id>` and nothing else (never the message, the traceback or
    the body). When the response has not started it sends the standard 500 envelope; when it has, the response is
    left incomplete and the server closes the connection. Lifespan and websocket scopes pass through untouched.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_tracked(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_tracked)
        except Exception as exc:  # noqa: BLE001 - the last line of defence; type name only
            rid = str((scope.get("state") or {}).get("request_id") or uuid.uuid4().hex)
            log.error("unhandled exception: %s request_id=%s", type(exc).__name__, rid)
            if started:
                return
            body = json.dumps(envelope(ErrorCode.INTERNAL_ERROR, rid), separators=(",", ":")).encode()
            try:
                await send(
                    {
                        "type": "http.response.start",
                        "status": 500,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode()),
                            (b"x-request-id", rid.encode()),
                            (b"x-content-type-options", b"nosniff"),
                            (b"referrer-policy", b"no-referrer"),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
            except Exception as send_exc:  # noqa: BLE001 - client gone: nothing left to tell it
                log.error("unhandled exception: %s request_id=%s", type(send_exc).__name__, rid)


def _install_last_resort(app: FastAPI) -> None:
    """Wrap the middleware stack Starlette builds on the first request in `LastResort`."""
    build = app.build_middleware_stack

    def build_with_last_resort() -> ASGIApp:
        return LastResort(build())

    app.build_middleware_stack = build_with_last_resort  # type: ignore[method-assign]


def install_error_handlers(app: FastAPI) -> None:
    _install_last_resort(app)

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _resp(request, exc.status, exc.code, message=exc.message, details=exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        # Malformed JSON bodies surface as type json_invalid: a 400, not a schema error.
        if any(e.get("type") == "json_invalid" for e in errors):
            return _resp(request, 400, ErrorCode.VALIDATION_ERROR)
        details = [{"loc": list(e.get("loc", ())), "type": str(e.get("type", ""))} for e in errors]
        return _resp(request, 422, ErrorCode.VALIDATION_ERROR, details=details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return _resp(request, 404, ErrorCode.NOT_FOUND)
        if exc.status_code == 405:
            resp = _resp(request, 405, ErrorCode.VALIDATION_ERROR)
            resp.headers["Allow"] = exc.headers.get("Allow", "") if exc.headers else ""
            return resp
        if exc.status_code == 413:
            return _resp(request, 413, ErrorCode.FILE_TOO_LARGE)
        return _resp(request, 400, ErrorCode.VALIDATION_ERROR)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # ServerErrorMiddleware re-raises after this response; LastResort logs it (type name only) and stops it.
        return _resp(request, 500, ErrorCode.INTERNAL_ERROR)
