"""Conditional mail updates missing from the pinned Microsoft MCP tool schema.

Listings and draft creation use MCP. Versioned GET and PATCH reuse the resolved
connector's OAuth state and policy, so there is no second credential lifecycle.
"""

from __future__ import annotations

import copy
from typing import Any
from urllib.parse import quote

from app.services.url_safety import guarded_async_client

SLUG = "microsoft_365_mail"
UPDATE = "update-shared-mailbox-message"
GET = "get-shared-mailbox-message"


def conditional_tool_schema(slug: str, name: str, schema: dict) -> dict:
    """Require a version token for the curated Microsoft message update tool."""
    if slug != SLUG or name != UPDATE:
        return schema
    result = copy.deepcopy(schema)
    result.setdefault("properties", {})["If-Match"] = {
        "type": "string",
        "minLength": 1,
        "description": "Exact @odata.etag from a fresh message read; required to preserve concurrent staff edits.",
    }
    result["required"] = list(
        dict.fromkeys([*(result.get("required") or []), "If-Match"])
    )
    return result


async def conditional_update(auth: dict, payload: dict) -> Any:
    """Apply one supported message edit against its exact current version."""
    from app.agentive.connectors.mcp_oauth import bearer_headers_from_oauth

    etag = payload.get("If-Match")
    user = payload.get("userId")
    message = payload.get("messageId")
    body = payload.get("body")
    if (
        not isinstance(etag, str)
        or not etag
        or etag in {"*", "no-etag-found"}
        or "\r" in etag
        or "\n" in etag
        or not isinstance(user, str)
        or not user
        or not isinstance(message, str)
        or not message
        or not isinstance(body, dict)
        or set(body) not in ({"categories"}, {"body"})
    ):
        raise ValueError(
            "Conditional mail update requires exact identity, ETag and category or draft body"
        )
    headers = bearer_headers_from_oauth(auth.get("oauth"))
    if not headers:
        raise PermissionError("Microsoft mail needs reauthorization")
    headers.update({"If-Match": etag, "Prefer": 'outlook.body-content-type="text"'})
    url = f"https://graph.microsoft.com/v1.0/users/{quote(user, safe='')}/messages/{quote(message, safe='')}"
    async with guarded_async_client(timeout=30, follow_redirects=False) as http:
        response = await http.patch(url, headers=headers, json=body)
        response.raise_for_status()
        return response.json()


async def read_message_with_version(auth: dict, payload: dict) -> Any:
    """Preserve Graph's body ETag, which the pinned MCP serializer removes."""
    from app.agentive.connectors.mcp_oauth import bearer_headers_from_oauth

    user, message = payload.get("userId"), payload.get("messageId")
    if (
        set(payload) != {"userId", "messageId", "includeHeaders"}
        or payload.get("includeHeaders") is not True
        or not isinstance(user, str)
        or not user
        or not isinstance(message, str)
        or not message
    ):
        raise ValueError("Versioned mail read requires an exact mailbox and message")
    headers = bearer_headers_from_oauth(auth.get("oauth"))
    if not headers:
        raise PermissionError("Microsoft mail needs reauthorization")
    headers.update(
        {
            "Prefer": 'outlook.body-content-type="text"',
            "Accept": "application/json;odata.metadata=full",
        }
    )
    url = f"https://graph.microsoft.com/v1.0/users/{quote(user, safe='')}/messages/{quote(message, safe='')}"
    async with guarded_async_client(timeout=30, follow_redirects=False) as http:
        response = await http.get(url, headers=headers)
        response.raise_for_status()
        result = response.json()
        etag = result.get("@odata.etag") or response.headers.get("ETag")
        if not isinstance(etag, str) or not etag or etag in {"*", "no-etag-found"}:
            raise ValueError("Outlook did not provide an exact message ETag")
        return {**result, "@odata.etag": etag}
