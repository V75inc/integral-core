"""Exact App-installation grant for Core's private metering feeds."""

from dataclasses import asdict, dataclass
from datetime import datetime

from jvspatial.db import get_database_manager
from jvspatial.db.postgres import PostgresDB

from app.agentive.harness.model_metering import replay_web_chat_metering
from app.agentive.services.profile_management import require_profile_manager
from app.agentive.services.web_chat_analytics import replay_completed_interactions
from app.api.errors import InsufficientPermissionsError
from app.models.nodes import App, OperationalModel
from app.services.entitlements import require_installed_app_entitlement

_PACKAGE = "agent-analytics"
_OPERATION = "sync_public_web_chat_metering"


@dataclass(frozen=True)
class MeteringLease:
    app_id: str
    workspace_id: str
    profile_key: str
    definition_id: str
    principal_id: str


async def require_subscription(context, *, summary_only=False) -> MeteringLease:
    """Only the registered execution command, not a query or a public agent."""
    allowed = (
        context.read_only
        and context.operation_key
        in {"web_chat_metering_overview", "web_chat_metering_models"}
        if summary_only
        else not context.read_only and context.operation_key == _OPERATION
    )
    if not allowed or context.actor_kind != "human" or context.bundle_slug != _PACKAGE:
        raise InsufficientPermissionsError("Agent Analytics subscription unavailable")
    await require_profile_manager(context.user_id, context.workspace_id)
    app = await App.get(context.app_id)
    if (
        app is None
        or app.workspace_id != context.workspace_id
        or app.lifecycle_state != "active"
        or app.visibility != "private"
        or app.source_operational_model_slug != _PACKAGE
        or not app.installed_from_library_id
        or not app.active_definition_id
    ):
        raise InsufficientPermissionsError("Agent Analytics subscription unavailable")
    package = await OperationalModel.get(app.installed_from_library_id)
    if (
        package is None
        or not package.library_package
        or package.metadata.get("slug") != _PACKAGE
        or package.metadata.get("signature_verified") is not True
    ):
        raise InsufficientPermissionsError(
            "Signed Agent Analytics installation required"
        )
    await require_installed_app_entitlement(app)
    settings = app.settings or {}
    profile_key = settings.get("metering_profile_key")
    if (
        settings.get("metering_enabled") is not True
        or not isinstance(profile_key, str)
        or not 0 < len(profile_key) <= 256
        or profile_key.strip() != profile_key
    ):
        raise InsufficientPermissionsError(
            "Select a profile and enable its metering subscription"
        )
    return MeteringLease(
        app.id, app.workspace_id, profile_key, app.active_definition_id, context.user_id
    )


async def read_subscription_page(
    context,
    *,
    stream: str,
    since: datetime,
    until: datetime,
    cursor: str | None,
) -> dict:
    """Take one bounded page on the App's current subscription; never accept a profile argument."""
    lease = await require_subscription(context)
    selection = {
        "workspace_id": lease.workspace_id,
        "profile_key": lease.profile_key,
        "since": since,
        "until": until,
        "after_id": cursor,
        "limit": 100,
    }
    if stream == "model_calls":
        calls, next_cursor = await replay_web_chat_metering(**selection)
        facts = [call.model_dump(mode="json") for call in calls]
    elif stream == "completed_interactions":
        db = get_database_manager().get_prime_database()
        while hasattr(db, "inner"):
            db = db.inner
        if not isinstance(db, PostgresDB):
            raise RuntimeError("Metering requires the PostgreSQL receipt store")
        rows, next_cursor = await replay_completed_interactions(db, **selection)
        facts = [
            {
                **asdict(row),
                "web_chat": row.web_chat.model_dump(mode="json"),
                "completed_at": row.completed_at.isoformat(),
            }
            for row in rows
        ]
    else:
        raise ValueError("Unsupported metering stream")
    if await require_subscription(context) != lease:
        raise InsufficientPermissionsError("Metering subscription changed during read")
    return {
        "workspace_id": lease.workspace_id,
        "profile_key": lease.profile_key,
        "stream": stream,
        "facts": facts,
        "cursor": next_cursor,
    }
