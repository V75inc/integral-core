"""Opt-in cookie transport for the existing browser authentication endpoints."""

import json
import re
import secrets
from urllib.parse import urlsplit

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings

_COOKIE = "__Host-integral-refresh"
_PATHS = {
    "/api/auth/login",
    "/api/auth/signup",
    "/api/auth/refresh",
    "/api/auth/logout",
}


class BrowserSessionMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path")
        if scope["type"] != "http" or path not in _PATHS or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        handle = request.headers.get("x-integral-browser-session")
        if handle is None:
            await self.app(scope, receive, send)
            return
        origin = request.headers.get("origin", "")
        # A browser supplies Origin on POST. Never trust a wildcard CORS entry.
        allowed = {
            f"{request.url.scheme}://{request.url.netloc}",
            settings.FRONTEND_ORIGIN.rstrip("/"),
        }
        parsed = urlsplit(origin) if origin and origin in allowed else None
        if parsed is None or not (
            parsed.scheme == "https"
            or (
                parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        ):
            await JSONResponse({"detail": "Untrusted browser origin"}, 403)(
                scope, receive, send
            )
            return

        if path.endswith(("/login", "/signup")):
            handle = secrets.token_hex(16)
        elif not re.fullmatch(r"[a-f0-9]{32}", handle):
            await JSONResponse({"detail": "Invalid browser session"}, 401)(
                scope, receive, send
            )
            return
        cookie_name = f"{_COOKIE}-{handle}"

        if path.endswith("/refresh"):
            token = request.cookies.get(cookie_name)
            if not token:
                await JSONResponse({"detail": "Browser session expired"}, 401)(
                    scope, receive, send
                )
                return
            # Consume the client's empty JSON request before providing the native
            # refresh endpoint with the cookie. Never merge client credentials.
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 1024:
                    await Response(status_code=413)(scope, receive, send)
                    return
            body = json.dumps({"refresh_token": token}).encode()
            scope = dict(scope, headers=list(scope["headers"]))
            headers = MutableHeaders(scope=scope)
            headers["content-length"] = str(len(body))
            headers["content-type"] = "application/json"
            consumed = False
            original_receive = receive

            async def refresh_body() -> Message:
                nonlocal consumed
                if consumed:
                    return await original_receive()
                consumed = True
                return {"type": "http.request", "body": body, "more_body": False}

            receive = refresh_body

        scope = dict(scope, headers=list(scope["headers"]))
        MutableHeaders(scope=scope)["accept-encoding"] = "identity"
        start = None
        chunks = bytearray()

        async def browser_response(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                if path.endswith("/logout"):
                    cookie = Response()
                    cookie.delete_cookie(
                        cookie_name,
                        path="/",
                        secure=True,
                        httponly=True,
                        samesite="strict",
                    )
                    MutableHeaders(scope=message).append(
                        "set-cookie", cookie.headers["set-cookie"]
                    )
                elif 200 <= message["status"] < 300:
                    start = message
                    return
            if start is None or message["type"] != "http.response.body":
                await send(message)
                return
            chunks.extend(message.get("body", b""))
            if message.get("more_body"):
                return
            # The native login, signup and refresh routes return one JSON object.
            payload = json.loads(chunks)
            refresh = payload.pop("refresh_token", None)
            payload["browser_session"] = handle
            payload["browser_renewable"] = bool(refresh or path.endswith("/refresh"))
            response = JSONResponse(payload, status_code=start["status"])
            for key, value in start["headers"]:
                if key.lower() not in {
                    b"content-length",
                    b"content-type",
                    b"cache-control",
                }:
                    response.raw_headers.append((key, value))
            response.headers["cache-control"] = "no-store"
            if refresh:
                response.set_cookie(
                    cookie_name,
                    refresh,
                    max_age=payload.get("refresh_expires_in"),
                    path="/",
                    secure=True,
                    httponly=True,
                    samesite="strict",
                )
            elif not path.endswith("/refresh"):
                response.delete_cookie(
                    cookie_name, path="/", secure=True, httponly=True, samesite="strict"
                )
            await response(scope, receive, send)

        await self.app(scope, receive, browser_response)
