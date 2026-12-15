"""Small stdio MCP server for Zoom meetings through a Server-to-Server OAuth app.

Credentials come from the encrypted Connector auth state. They are never logged or returned.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx
from mcp.server.fastmcp import FastMCP

TOKEN_URL = "https://zoom.us/oauth/token"
API_URL = "https://api.zoom.us/v2"
TIMEOUT_SECONDS = 20.0

mcp = FastMCP("Integral Zoom Server-to-Server")


def _env(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise ValueError(f"Zoom is not configured: {name} is missing on the Connector.")
    return value


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def _token(http: httpx.Client) -> dict[str, Any]:
    reply = http.post(
        TOKEN_URL,
        params={
            "grant_type": "account_credentials",
            "account_id": _env("ZOOM_ACCOUNT_ID"),
        },
        auth=(_env("ZOOM_CLIENT_ID"), _env("ZOOM_CLIENT_SECRET")),
    )
    if reply.status_code != 200:
        raise ValueError(f"Zoom refused the sign-in ({reply.status_code}).")
    return reply.json()


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    with _client() as http:
        token = _token(http)["access_token"]
        reply = http.request(
            method,
            API_URL + path,
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
    # Deleting a meeting that is already gone is done.
    if method == "DELETE" and reply.status_code == 404:
        return {}
    if reply.status_code >= 300:
        try:
            said = str(reply.json().get("message") or "")[:200]
        except ValueError:
            said = ""
        raise ValueError(f"Zoom said: {said or reply.status_code}")
    return reply.json() if reply.content else {}


def _utc(value: str) -> str:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _meeting_id(value: str) -> str:
    text = str(value or "").strip()
    if not text.isdigit():
        raise ValueError("meeting_id must be a Zoom meeting number.")
    return text


@mcp.tool()
def check_sign_in() -> dict[str, Any]:
    """Confirm Zoom accepts the credentials and list the app's scopes."""
    with _client() as http:
        return {"ok": True, "scopes": str(_token(http).get("scope") or "")}


@mcp.tool()
def create_meeting(topic: str, start_time: str, duration: int = 30) -> dict[str, Any]:
    """Schedule a meeting for the host. start_time is ISO 8601."""
    made = _call(
        "POST",
        f"/users/{quote(_env('ZOOM_HOST_EMAIL'), safe='@.')}/meetings",
        {
            "topic": (topic or "Meeting")[:200],
            "type": 2,
            "start_time": _utc(start_time),
            "timezone": "UTC",
            "duration": max(15, min(int(duration), 480)),
            "settings": {"join_before_host": False, "waiting_room": True},
        },
    )
    return {"meeting_id": str(made.get("id") or ""), "join_url": made.get("join_url")}


@mcp.tool()
def update_meeting(
    meeting_id: str, start_time: str, duration: int = 30
) -> dict[str, Any]:
    """Move a meeting to a new time."""
    _call(
        "PATCH",
        f"/meetings/{_meeting_id(meeting_id)}",
        {
            "start_time": _utc(start_time),
            "timezone": "UTC",
            "duration": max(15, min(int(duration), 480)),
        },
    )
    return {"ok": True}


@mcp.tool()
def delete_meeting(meeting_id: str) -> dict[str, Any]:
    """Cancel a meeting."""
    _call("DELETE", f"/meetings/{_meeting_id(meeting_id)}")
    return {"ok": True}


if __name__ == "__main__":
    mcp.run()
