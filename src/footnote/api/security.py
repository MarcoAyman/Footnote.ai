"""LocalGuard: pure ASGI hardening for a loopback-only API (plan 4.5). No CORS middleware exists at all.

Order of checks: Host (DNS rebinding) -> Origin -> CSRF header on state-changing methods -> body size.
Rejections are written here as the standard envelope, with the request id the rest of the app also uses.

Body size: a declared Content-Length over the cap is refused before the app runs. A chunked body is counted while
the app reads it; on overflow the guard sets `scope["state"][BODY_TOO_LARGE]` and raises. FastAPI turns an
exception raised while it parses a JSON or form body into a 400, so once the flag is set the guard replaces
whatever response the app starts with 413 `file_too_large`.
"""

from __future__ import annotations

import json
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from footnote.api.errors import ApiError, envelope
from footnote.settings import Settings, get_settings
from footnote.types import ErrorCode

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
BODY_TOO_LARGE = "body_too_large"  # scope["state"] flag set when a streamed body passes api.max_upload_bytes


def check_pdf_head(first_bytes: bytes, settings: Settings | None = None) -> None:
    s = settings or get_settings()
    if not first_bytes.startswith(s.api.pdf_magic.encode("ascii")):
        raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE)


class LocalGuard:
    def __init__(self, app: ASGIApp, settings: Settings | None = None) -> None:
        self.app = app
        self.s = settings or get_settings()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await self.app(scope, receive, send)
            return

        api = self.s.api
        request_id = uuid.uuid4().hex
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")
        started = False

        def extra_headers() -> list[tuple[bytes, bytes]]:
            out = [
                (b"x-request-id", request_id.encode()),
                (b"x-content-type-options", b"nosniff"),
                (b"referrer-policy", b"no-referrer"),
            ]
            if any(marker in path for marker in api.no_store_markers):
                out.append((b"cache-control", b"no-store"))
            return out

        async def send_wrapped(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                owned = {k for k, _ in extra_headers()}
                hdrs = [(k, v) for k, v in message.get("headers", []) if k.lower() not in owned]
                message = {**message, "headers": hdrs + extra_headers()}
            await send(message)

        async def reject(status: int, code: ErrorCode) -> None:
            body = json.dumps(envelope(code, request_id), separators=(",", ":")).encode()
            await send_wrapped(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send_wrapped({"type": "http.response.body", "body": body})

        if headers.get("host") not in api.allowed_hosts:
            await reject(400, ErrorCode.FORBIDDEN)
            return
        origin = headers.get("origin")
        if origin is not None and origin not in api.allowed_origins:
            await reject(403, ErrorCode.FORBIDDEN)
            return
        if method not in SAFE_METHODS and headers.get(api.csrf_header.lower()) != api.csrf_value:
            await reject(403, ErrorCode.FORBIDDEN)
            return

        limit = api.max_upload_bytes
        declared = headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await reject(413, ErrorCode.FILE_TOO_LARGE)
            return

        seen = 0
        replaced = False

        async def counting_receive() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    state[BODY_TOO_LARGE] = True
                    raise ApiError(ErrorCode.FILE_TOO_LARGE)
            return message

        async def send_checked(message: Message) -> None:
            # After an overflow the app's own answer (a 400 from body parsing, or anything else) is replaced.
            nonlocal replaced
            if replaced:
                return
            if message["type"] == "http.response.start" and state.get(BODY_TOO_LARGE):
                replaced = True
                await reject(413, ErrorCode.FILE_TOO_LARGE)
                return
            await send_wrapped(message)

        try:
            await self.app(scope, counting_receive, send_checked)
        except ApiError:
            if started:
                raise
            await reject(413, ErrorCode.FILE_TOO_LARGE)
