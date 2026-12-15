"""Opt-in pilot delivery of committed Core Web Chat usage to the signed App.

In-memory hints carry no data and are not a queue of record. A bounded
reconciliation pass replays the durable source even when no hint survived.
Never call a subscriber from the customer request or model dispatch path.
"""

import asyncio
import logging
import os
from datetime import UTC, datetime
from hashlib import sha256

from jvspatial.core.context import get_default_context

log = logging.getLogger(__name__)
_ON = "INTEGRAL_ENABLE_WEB_CHAT_METERING_SUBSCRIBER"
_MAX_HINTS = 32
_MAX_APPS = 8
_WAKE: asyncio.Event | None = None
_hints: set[tuple[str, str]] = set()


def hint_web_chat_metering(workspace_id: str, profile_key: str) -> None:
    """Best-effort latency hint; the worker's reconciliation is authoritative."""
    if _WAKE is None or len(_hints) >= _MAX_HINTS:
        return
    _hints.add((workspace_id, profile_key))
    _WAKE.set()


async def _refresh(rows, end):
    from app.middleware.permissions_cache import isolated_permissions_cache
    from app.services.app_operations.dispatch import invoke_app_operation

    for row in rows:
        values = row["context"]
        key = sha256(f"{row['id']}|{end}".encode()).hexdigest()
        try:
            with isolated_permissions_cache():
                await invoke_app_operation(
                    user_id=values.get("owner_user_id") or "",
                    workspace_id=values["workspace_id"],
                    app_id=row["id"],
                    operation_key="sync_public_web_chat_metering",
                    payload={"window_end": end},
                    idempotency_key=f"webchat-metering:{key}",
                )
        except Exception as exc:  # noqa: BLE001
            # The next reconciliation retries. No visitor content or credentials.
            log.info("Web Chat metering subscriber skipped: %s", type(exc).__name__)


async def _find(*, after=None, workspace_id=None, profile_key=None):
    selection = {
        "entity": "WorkspaceApp",
        "context.source_operational_model_slug": "agent-analytics",
        "context.lifecycle_state": "active",
        "context.visibility": "private",
        "context.settings.metering_enabled": True,
    }
    if after:
        selection["id"] = {"$gt": after}
    if workspace_id is not None and profile_key is not None:
        selection["context.workspace_id"] = workspace_id
        selection["context.settings.metering_profile_key"] = profile_key
    return await get_default_context().database.find(
        "node",
        selection,
        limit=_MAX_APPS,
        sort=[("id", 1)],
    )


async def _run():
    global _WAKE
    _WAKE = asyncio.Event()
    try:
        cursor = None
        while True:
            # Reconcile at least every two minutes, including after a restart.
            # A one-page cursor prevents a large deployment starving later apps.
            try:
                await asyncio.wait_for(_WAKE.wait(), timeout=120)
            except TimeoutError:
                pass
            await asyncio.sleep(8)  # coalesce bursts and leave customer traffic first
            now = datetime.now(UTC).replace(microsecond=0)
            end = now.isoformat()
            pending = tuple(_hints)
            _hints.clear()
            _WAKE.clear()
            try:
                selected = {}
                for workspace_id, profile_key in pending[:4]:
                    for row in await _find(
                        workspace_id=workspace_id, profile_key=profile_key
                    ):
                        selected[row["id"]] = row
                reconciliation = await _find(after=cursor)
                cursor = (
                    reconciliation[-1]["id"]
                    if len(reconciliation) == _MAX_APPS
                    else None
                )
                for row in reconciliation:
                    selected[row["id"]] = row
                await _refresh(list(selected.values())[: _MAX_APPS * 2], end)
            except Exception as exc:  # noqa: BLE001
                log.info(
                    "Web Chat metering reconciliation deferred: %s", type(exc).__name__
                )
    finally:
        _WAKE = None
        _hints.clear()


def start_web_chat_metering_subscriber() -> asyncio.Task | None:
    """Start the background subscriber only when explicitly enabled."""
    if os.getenv(_ON) != "1":
        return None
    return asyncio.create_task(_run(), name="web-chat-metering-subscriber")
