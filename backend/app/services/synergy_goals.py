"""Owner-curated goals inside the installed App, independent of source grants."""

from datetime import datetime, timezone

from jvspatial.core import Object

from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceConflictError,
)
from app.api.utils import export_node
from app.api.validators_common import compute_fold
from app.models.edges import CONTAINS
from app.models.nodes import Entry, EntryType, Track
from app.modules.synergy_discovery import SourceDiscovery
from app.modules.synergy_records import TRACKS, schema
from app.services.app_graph import get_track_attached_operational_model
from app.services.change_event import emit_change_event
from app.services.entry_listing import fetch_accessible_entries_page
from app.services.entry_type_service import create_entry_type_for_track
from app.services.membership_write_scope import membership_write_scope
from app.services.notification_paths import entry_path
from app.services.operational_model_graph import (
    is_shared_track_profile,
    sync_attached_manifest,
)
from app.services.permissions import can_view_entry, can_view_track, get_user_node
from app.services.resource_location import locate_resource
from app.services.synergy_decisions import fresh
from app.services.track_service import create_track_in_space
from app.services.view_scope import list_scoped_track_views
from app.services.workspace_permissions import can_access_workspace
from app.utils.time import utc_now_iso


class SynergyRecords(Object):
    """Private installation binding. Never infer Tracks from editable names."""

    workspace: str
    app: str
    tracks: dict[str, str]
    types: dict[str, str]


def binding(g):
    """Identify a private set of Tracks under the installed App."""
    from app.services.synergy_observer import _identifier

    return _identifier(SynergyRecords, g.workspace, g.app)


async def records(g):
    """Load only the binding for this installation."""
    row = await fresh(SynergyRecords, binding(g))
    if row and (row.workspace != g.workspace or row.app != g.app):
        raise InsufficientPermissionsError(message="Invalid record scope")
    return row


async def _default_form(user, tid, role):
    """Set the new private Feed's default. Never touch an existing or shared View."""
    track = await fresh(Track, tid)
    model = await get_track_attached_operational_model(track)
    views = await list_scoped_track_views(tid)
    if (
        not model
        or await is_shared_track_profile(model)
        or len(views) != 1
        or views[0].type != "feed"
        or not views[0].is_default
        or views[0].track_id != tid
        or views[0].operational_model_id != model.id
    ):
        raise ResourceConflictError(message="Unexpected goal track configuration")
    view = views[0]
    before = await export_node(view)
    view.default_entry_type_key = role
    view.updated_at = utc_now_iso()
    await view.save()
    await sync_attached_manifest(model)
    await emit_change_event(
        actor_kind="human",
        actor_id=user,
        action="view.update",
        resource_type="View",
        resource_id=view.id,
        before=before,
        after=await export_node(view),
        scope=f"track:{tid}",
    )


async def provision(host, user, update):
    """One deliberate, retry-safe owner action. No schedule or model consent."""
    g = host.template
    if (
        set(update) != {"version", "setup"}
        or update["setup"] != "goals"
        or user != g.principal
        or not host.admission
        or not isinstance(g.discovery, SourceDiscovery)
    ):
        raise InsufficientPermissionsError(message="Goal setup unavailable")
    async with membership_write_scope(g.workspace, principal_ids=(user,)):
        app = await host._app()
        owner = await get_user_node(user)
        if (
            not owner
            or owner.id != app.owner_user_id
            or await can_access_workspace(user, g.workspace) != "owner"
            or not host.reviewed_inputs
            or not await host.reviewed_inputs()
        ):
            raise InsufficientPermissionsError(message="Owner review required")
        if update["version"] != app.updated_at:
            raise ResourceConflictError(
                message="Reopen settings to review the latest version"
            )
        if await records(g):
            return
        tracks, types = {}, {}
        ctx = await app.get_context()
        for position, (role, (title, _, purpose)) in enumerate(TRACKS.items()):
            track = await create_track_in_space(
                user,
                title=title,
                purpose=purpose,
                visibility="private",
                workspace_id=g.workspace,
                app_id=g.app,
            )
            # Order only the four freshly created links. The owner can reorder
            # later in App details. A setup replay never rewrites that choice.
            edges = await ctx.find_edges_between(app.id, track.id, edge_class=CONTAINS)
            if len(edges) != 1:
                raise ResourceConflictError(message="Unexpected goal track binding")
            edges[0].position = position
            await edges[0].save()
            tracks[role] = track.id
        for role, (_, name, _) in TRACKS.items():
            kind = await create_entry_type_for_track(
                user,
                track_id=tracks[role],
                name=name,
                name_fold=compute_fold(name),
                form_schema=schema(role),
            )
            types[role] = kind.id
            await _default_form(user, tracks[role], role)
        await SynergyRecords.create(
            id=binding(g), workspace=g.workspace, app=g.app, tracks=tracks, types=types
        )


async def available(g, row, role):
    """Check current, private App containment and Track access."""
    tid = row.tracks[role]
    loc = await locate_resource("track", tid)
    if not loc or loc.app_id != g.app or loc.workspace_id != g.workspace:
        return False
    track = await fresh(Track, tid)
    kind = await fresh(EntryType, row.types[role])
    return bool(
        track
        and track.visibility == "private"
        and track.workspace_id == g.workspace
        and kind
        and not kind.is_template
        and kind.track_id == tid
        and await can_view_track(g.principal, tid)
    )


def describe(entry):
    """The only goal data the owner may include in the discovery instruction."""
    values = entry.custom_fields
    if (
        entry.status != "active"
        or entry.visibility != "inherit"
        or values.get("stage") != "Ready"
        or any(
            not isinstance(values.get(k), str) or not values[k].strip()
            for k in ("beneficiaries", "steward", "baseline", "target", "review")
        )
    ):
        return None
    try:
        due = datetime.fromisoformat(values["review"]).date()
    except ValueError:
        return None
    if due < datetime.now(timezone.utc).date():
        return None
    title = entry.title.strip()
    target = values["target"].strip()
    focus = values.get("focus") or ""
    if not isinstance(focus, str):
        return None
    focus = focus.strip()
    if (
        not title
        or len(title) > 130
        or len(target) > 180
        or len(focus) > 180
        or not (title + target + focus).isprintable()
    ):
        return None
    return {
        "id": entry.id,
        "version": f"{entry.record_revision}@{entry.updated_at}",
        "title": title,
        "target": target,
        "focus": focus,
        "path": entry_path(entry.id, entry.track_id),
    }


async def resolve(g, ref):
    """Recheck private ownership, exact Entry type, current ACL and revision."""
    if not isinstance(ref, dict) or set(ref) != {"id", "version"}:
        return None
    eid = ref["id"]
    if not isinstance(eid, str) or not eid.startswith("n.Entry.") or len(eid) > 128:
        return None
    row = await records(g)
    if not row or not await available(g, row, "goal"):
        return None
    loc = await locate_resource("entry", eid)
    if (
        not loc
        or loc.workspace_id != g.workspace
        or loc.app_id != g.app
        or loc.track_id != row.tracks["goal"]
        or not await can_view_entry(g.principal, eid)
    ):
        return None
    entry = await fresh(Entry, eid)
    if (
        not entry
        or entry.track_id != loc.track_id
        or entry.type_id != row.types["goal"]
    ):
        return None
    goal = describe(entry)
    return goal if goal and goal["version"] == ref["version"] else None


async def approve(host, policy, update, previous):
    """Bind an explicit choice to its exact reviewed version."""
    g = host.template
    if not policy.enabled:
        return None
    if previous and "goal" not in update:
        raise BadRequestError(message="Review the selected goal")
    ref = update.get("goal")
    if ref is None:
        return None
    if (
        not host.admission
        or not isinstance(g.discovery, SourceDiscovery)
        or not policy.cloud_review
        or not await resolve(g, ref)
    ):
        raise BadRequestError(message="Goal unavailable or changed. Review it again.")
    return ref


async def options(g, pin):
    """Offer only currently visible Goals. A stale choice needs an explicit change."""
    row = await records(g)
    if not row:
        return {"tracks": {}, "choices": [], "stale": bool(pin)}
    tracks = {}
    for role in TRACKS:
        if await available(g, row, role):
            tracks[role] = row.tracks[role]
    goals = []
    more = False
    if "goal" in tracks:
        entries, page = await fetch_accessible_entries_page(
            g.principal,
            workspace_id=g.workspace,
            track_id=tracks["goal"],
            status="active",
            filters=[{"field": "type_id", "op": "eq", "value": row.types["goal"]}],
            order_by=[("updated_at", -1)],
            limit=25,
            include_total=False,
        )
        goals = [d for entry in entries if (d := describe(entry))]
        more = bool(page.get("has_more"))
    selected = await resolve(g, pin) if pin else None
    if selected and selected not in goals:
        goals.insert(0, selected)
    return {
        "tracks": tracks,
        "choices": goals,
        "installed": True,
        "more": more,
        "selected": selected["id"] if selected else None,
        "stale": bool(pin and not selected),
    }


def instruction(g):
    """Keep the workspace mission and a narrower goal distinct for both passes."""
    goal = getattr(g, "focus_goal", None)
    if not goal:
        return g.policy.intent
    text = f"Mission: {g.policy.intent}. Prioritize this goal: {goal['title']}. Target: {goal['target']}."
    return text + (" Look for: " + goal["focus"] if goal["focus"] else "")
