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
from app.modules.synergy_outcomes import (
    OUTCOME,
    Outcome,
    authorized_context,
    outcome_schema,
)
from app.modules.synergy_records import TRACK_ICONS, TRACKS, schema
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
    retained_tracks: dict[str, str] = {}
    retained_types: dict[str, str] = {}


def outcome_key(row):
    """Resolve the current binding while retaining earlier goal-based installations."""
    return "outcome" if "outcome" in getattr(row, "tracks", {}) else "goal"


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


async def source_tracks(g):
    """Exclude only legacy, still-contained inputs once all four roles exist."""
    if getattr(g, "inputs", ()):
        return frozenset()
    row = await records(g)
    if not row or set(row.tracks) != set(TRACKS) or len(set(row.tracks.values())) != 4:
        return frozenset()
    result = set()
    for tid in {g.needs, g.offers}.difference(row.tracks.values()):
        loc = await locate_resource("track", tid)
        if loc and (loc.workspace_id, loc.app_id, loc.track_id) == (
            g.workspace,
            g.app,
            tid,
        ):
            result.add(tid)
    return frozenset(result)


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
        or update["setup"] not in ("goals", "outcomes")
        or user != g.principal
        or not host.admission
        or not (
            getattr(host, "records_only", False)
            or isinstance(g.discovery, SourceDiscovery)
        )
    ):
        raise InsufficientPermissionsError(message="Outcome setup unavailable")
    # Historical signed, single-record products keep their existing contract.
    # A fresh records-only installation cannot start observation or create
    # legacy configuration Tracks, even on a retry from an older client.
    modern = getattr(host, "records_only", False) or getattr(
        g, "workspace_purpose", False
    )
    if update["setup"] == "outcomes" and not modern:
        raise InsufficientPermissionsError(message="Outcome setup unavailable")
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
        layout = {"outcome": OUTCOME} if modern else TRACKS
        ctx = await app.get_context()
        for position, (role, (title, _, purpose)) in enumerate(layout.items()):
            track = await create_track_in_space(
                user,
                title=title,
                icon="target" if role == "outcome" else TRACK_ICONS[role],
                purpose=purpose,
                visibility="private",
                workspace_id=g.workspace,
                app_id=g.app,
                _catalog_installer=host,
            )
            # Order only freshly created links. The owner can reorder
            # later in App details. A setup replay never rewrites that choice.
            edges = await ctx.find_edges_between(app.id, track.id, edge_class=CONTAINS)
            if len(edges) != 1:
                raise ResourceConflictError(message="Unexpected goal track binding")
            edges[0].position = position
            await edges[0].save()
            tracks[role] = track.id
        for role, (_, name, _) in layout.items():
            kind = await create_entry_type_for_track(
                user,
                track_id=tracks[role],
                name=name,
                name_fold=compute_fold(name),
                form_schema=(outcome_schema() if role == "outcome" else schema(role)),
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


def describe(entry, *, native=False):
    """The only goal data the owner may include in the discovery instruction."""
    values = entry.custom_fields or {}
    if not isinstance(values, dict):
        return None
    if (
        entry.status != "active"
        or entry.visibility != "inherit"
        or values.get("stage") != ("Active" if native else "Ready")
    ):
        return None
    # Old review dates stay binding. A new goal need not predict a measurement plan.
    if values.get("review") not in (None, ""):
        try:
            due = datetime.fromisoformat(values["review"]).date()
        except (ValueError, TypeError):
            return None
        if due < datetime.now(timezone.utc).date():
            return None
    title = (entry.title or "").strip()
    target = values.get("target") or ""
    if not isinstance(target, str):
        return None
    target = target.strip()
    focus = values.get("focus") or ""
    if not isinstance(focus, str):
        return None
    focus = focus.strip()
    if (
        not title
        or (not 5 <= len(title) <= 180 if native else len(title) > 130)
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
    if not row or not await available(g, row, outcome_key(row)):
        return None
    loc = await locate_resource("entry", eid)
    if (
        not loc
        or loc.workspace_id != g.workspace
        or loc.app_id != g.app
        or loc.track_id != row.tracks[outcome_key(row)]
        or not await can_view_entry(g.principal, eid)
    ):
        return None
    entry = await fresh(Entry, eid)
    if (
        not entry
        or entry.track_id != loc.track_id
        or entry.type_id != row.types[outcome_key(row)]
    ):
        return None
    goal = describe(entry)
    return goal if goal and goal["version"] == ref["version"] else None


async def approve(host, policy, update, previous):
    """Bind an explicit choice to its exact reviewed version."""
    g = host.template
    if not policy.enabled:
        return None
    if getattr(g, "workspace_purpose", False):
        if update.get("goal") is not None or not host.admission:
            raise BadRequestError(message="Review the workspace purpose instead")
        if policy.goal_track and not await native_binding(g, policy.goal_track):
            raise BadRequestError(message="The private Goals track is unavailable")
        return None
    if previous and "goal" not in update:
        raise BadRequestError(message="Review the selected goal")
    ref = update.get("goal")
    if getattr(g, "inputs", ()) and ref != {
        "id": g.objective,
        "version": g.objective_revision,
    }:
        raise BadRequestError(
            message="Review the signed goal before enabling discovery"
        )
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
    for role in row.tracks:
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
            filters=[
                {"field": "type_id", "op": "eq", "value": row.types[outcome_key(row)]}
            ],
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
    policy = discovery_policy(g)
    from app.modules.synergy_outcomes import single_scope

    if selected := single_scope(g):
        return {
            "outcome": selected["title"],
            "guardrails": list(selected["guardrails"]),
            "verification": selected["target"],
            "intent": selected["focus"],
        }
    purpose = policy.intent
    if getattr(policy, "priorities", ""):
        purpose += f" What matters: {policy.priorities}"
    if getattr(policy, "measure", ""):
        purpose += f" Signs of progress: {policy.measure}"
    if not goal:
        return " ".join([purpose, *getattr(policy, "parallel_goals", ())])
    text = f"Mission: {purpose}. Intended outcome: {goal['title']}."
    if goal.get("target"):
        text += f" Target: {goal['target']}."
    return text + (" Intent and boundaries: " + goal["focus"] if goal["focus"] else "")


# This mode is deliberately separate from older installations in which a
# reviewed, single goal is pinned to the signed source grant.
async def native_binding(g, track_id):
    """A configured goal Track is never an additional evidence source."""
    row = await records(g)
    if not (
        getattr(g, "workspace_purpose", False)
        and isinstance(g.discovery, SourceDiscovery)
        and row
        and row.tracks.get(outcome_key(row)) == track_id
        and row.types.get(outcome_key(row))
        and track_id not in {g.needs, g.offers}
        and await available(g, row, outcome_key(row))
    ):
        return None
    kind = await fresh(EntryType, row.types[outcome_key(row)])
    stage = next(
        (
            f
            for f in (kind.form_schema or {}).get("fields", [])
            if f.get("key") == "stage"
        ),
        {},
    )
    return (
        row
        if stage.get("type") == "select" and "Active" in stage.get("enum", [])
        else None
    )


async def owner_revision(entry, workspace, owner_ids):
    """Only a current, human owner-authored revision can direct paid review.

    The command outbox fact commits with native CRUD. A changed author,
    missing fact, automation or an edit by a collaborator fails closed.
    """
    from jvspatial.core.context import get_default_context

    from app.services.app_operations.event_outbox import (
        event_outbox_object_id,
        revision_event_fact_id,
    )

    action = "entry.create" if entry.record_revision == 1 else "entry.update"
    key = revision_event_fact_id(
        workspace_id=workspace,
        namespace="entry-command-v1",
        subject_id=entry.id,
        revision=entry.record_revision,
        action=action,
    )
    doc = await get_default_context().database.get(
        "object", event_outbox_object_id(key)
    )
    fact = (doc or {}).get("context") or {}
    event = fact.get("event") or {}
    after = event.get("after") or {}
    return bool(
        fact.get("workspace_id") == workspace
        and event.get("action") == action
        and event.get("resource_id") == entry.id
        and event.get("resource_type") == "Entry"
        and event.get("scope") == "track:" + entry.track_id
        and event.get("actor_kind") == "human"
        and event.get("actor_id") in owner_ids
        and after.get("record_revision") == entry.record_revision
        and after.get("updated_at") == entry.updated_at
        and after.get("title") == entry.title
        and after.get("custom_fields") == entry.custom_fields
    )


async def active_outcomes(g):
    """Return a complete bounded snapshot, or None if it cannot be trusted.

    No body, attachment, user identity or free-form metadata enters a model
    prompt. The last permitted revision is checked again before disclosure,
    publication and every Field read. A missing Track never means broad mode.
    """
    from app.middleware.permissions_cache import isolated_permissions_cache
    from app.services.workspace_governance import ordinary_authority_only

    with ordinary_authority_only(), isolated_permissions_cache():
        track = g.policy.goal_track
        row = await native_binding(g, track)
        actor = await get_user_node(g.principal)
        if (
            not row
            or not actor
            or await can_access_workspace(g.principal, g.workspace) != "owner"
        ):
            return None
        owner_ids = {actor.id, g.principal}
        selected = []
        cursor = None
        for _ in range(8):
            entries, meta = await fetch_accessible_entries_page(
                g.principal,
                workspace_id=g.workspace,
                track_id=track,
                status="active",
                filters=[
                    {
                        "field": "type_id",
                        "op": "eq",
                        "value": row.types[outcome_key(row)],
                    }
                ],
                order_by=[("updated_at", 1)],
                cursor=cursor,
                limit=50,
                include_total=False,
            )
            for entry in entries:
                if (entry.custom_fields or {}).get("stage") != "Active":
                    continue
                entry = await fresh(Entry, entry.id)
                if (
                    not entry
                    or entry.track_id != track
                    or entry.type_id != row.types[outcome_key(row)]
                    or entry.author_id not in owner_ids
                    or entry.provenance.source != "human"
                    or not await can_view_entry(g.principal, entry.id)
                ):
                    continue
                if not (goal := describe(entry, native=True)):
                    continue
                if not await owner_revision(entry, g.workspace, owner_ids):
                    continue
                if outcome_key(row) == "outcome":
                    try:
                        config = Outcome.parse(entry.custom_fields)
                    except ValueError:
                        continue
                    if not authorized_context(g, config):
                        continue
                    goal.update(
                        context=config.context,
                        guardrails=tuple(r.rule for r in config.guardrails),
                    )
                selected.append((entry.created_at or "", entry.id, goal))
            if not meta.get("has_more"):
                break
            cursor = meta.get("next_cursor")
            if not cursor:
                return None
        else:
            return None
        # Stable order across edits. Refuse ambiguous mappings and partial packets.
        goals = tuple(x[2] for x in sorted(selected, key=lambda x: x[:2]))
        # V2 binds findings to IDs even for Outcomes with the same title.
        # Earlier combined prompts still use title-based guidance.
        if outcome_key(row) != "outcome" and len(
            {x["title"].casefold() for x in goals}
        ) != len(goals):
            return None
        return goals


def discovery_policy(g):
    """Project the current goal records for inference only, never for grants."""
    goals = getattr(g, "goal_snapshot", None)
    if goals is None:
        return g.policy
    if not goals:
        raise ValueError("No active goals")
    from app.modules.synergy import GoalGuidance

    first, *rest = goals
    return g.policy.model_copy(
        update={
            "intent": first["title"],
            "priorities": first["focus"],
            "measure": first["target"],
            "parallel_goals": tuple(x["title"] for x in rest),
            "parallel_guidance": tuple(
                GoalGuidance(
                    outcome=x["title"], priorities=x["focus"], measure=x["target"]
                )
                for x in rest
                if x["focus"] or x["target"]
            ),
        }
    )
