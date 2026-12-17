"""Task capture over canonical Entries, never a separate task or execution store."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from jvspatial.core.context import get_default_context

from app.api.errors import (
    BadRequestError,
    InsufficientPermissionsError,
    ResourceConflictError,
    ResourceNotFoundError,
)
from app.contracts.task_semantics import (
    FieldOutcome,
    TaskSemantics,
    validate_task_semantics,
)
from app.models.edges import CONTAINS, HAS_OPERATIONAL_MODEL
from app.models.nodes import App, EntryType, Track
from app.schemas.policy import Resource, Subject
from app.schemas.tasks import TaskDestination, TaskDestinationPage, TaskDraft
from app.services.app_graph import get_track_attached_operational_model
from app.services.entry_access_projection import candidate_query
from app.services.permissions import iter_user_accessible_entry_batches
from app.services.policy_engine import evaluate
from app.services.query_boundary import decide_app
from app.services.release_admission import release_admission
from app.services.resource_location import ACTIVE_APP_STATES, locate_resource
from app.services.task_visibility import _declared_type_ids


@dataclass(frozen=True)
class TaskDefinition:
    track: Track
    entry_type: EntryType
    semantics: TaskSemantics
    fingerprint: str

    def key(self, field_id: str | None) -> str | None:
        if field_id is None:
            return None
        return next(
            field["key"]
            for field in self.entry_type.form_schema["fields"]
            if field["id"] == field_id
        )

    @property
    def outcome_key(self) -> str | None:
        return (
            self.key(self.semantics.outcome.field_id)
            if isinstance(self.semantics.outcome, FieldOutcome)
            else None
        )

    @property
    def due_key(self) -> str | None:
        return self.key(self.semantics.due_date_field_id)

    def outcome(self, title: str, fields: dict) -> str:
        value = fields.get(self.outcome_key) if self.outcome_key else title
        return value if isinstance(value, str) else ""


def normalize_outcome(value: str) -> str:
    """Exact normalized identity, not semantic entity matching."""
    return " ".join(value.casefold().split())


async def task_definition(track: Track, entry_type: EntryType) -> TaskDefinition:
    """Resolve a valid published definition, not a name or arbitrary field guess."""
    profile = await get_track_attached_operational_model(track)
    graph = get_default_context()
    if (
        entry_type.track_id != track.id
        or entry_type.is_template
        or profile is None
        or profile.status != "published"
        or len(
            await graph.find_edges_between(
                track.id, profile.id, edge_class=HAS_OPERATIONAL_MODEL
            )
        )
        != 1
        or len(
            await graph.find_edges_between(
                profile.id, entry_type.id, edge_class=CONTAINS
            )
        )
        != 1
    ):
        raise ResourceNotFoundError(message="Published task type not available")
    schema = entry_type.form_schema
    try:
        semantics = validate_task_semantics(
            schema.get("task_semantics"), schema.get("fields", [])
        )
        fingerprint = hashlib.sha256(
            json.dumps(
                [profile.id, profile.version_number, entry_type.id, schema],
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        ).hexdigest()
    except (ValueError, TypeError, AttributeError) as exc:
        raise BadRequestError(
            message="The selected type does not declare valid task semantics"
        ) from exc
    return TaskDefinition(track, entry_type, semantics, fingerprint)


async def admit_destination(
    *,
    user_id: str,
    workspace_id: str,
    track_id: str,
    entry_type_id: str,
    native_user: bool,
) -> TaskDefinition:
    """Current canonical destination and ordinary read/create authority."""
    location = await locate_resource(
        "track", track_id, allowed_app_states=ACTIVE_APP_STATES
    )
    if location is None or location.workspace_id != workspace_id:
        raise ResourceNotFoundError(message="Task destination not available")
    parent = await App.get(location.app_id) if location.app_id else None
    if (location.app_id and parent is None) or not decide_app(
        parent, native_user=native_user
    ).allowed:
        raise InsufficientPermissionsError(
            message="Use the App's declared authoring workflow"
        )
    subject = Subject(kind="human", id=user_id)
    for action, resource in (
        ("track.read", Resource(kind="track", id=track_id, scope=f"track:{track_id}")),
        ("entry.create", Resource(kind="entry", id="", scope=f"track:{track_id}")),
    ):
        if not (
            await evaluate(
                subject=subject, action=action, resource=resource, _dry_run=True
            )
        ).allowed:
            raise InsufficientPermissionsError(message="Task destination not available")
    track = await Track.find_one({"id": track_id})
    entry_type = await EntryType.find_one({"id": entry_type_id})
    if track is None or entry_type is None:
        raise ResourceNotFoundError(message="Task destination not available")
    return await task_definition(track, entry_type)


async def list_task_destinations(
    *, user_id: str, workspace_id: str
) -> TaskDestinationPage:
    """List up to 50 current, native-authorable destinations without granting access."""
    async with release_admission(user_id, workspace_id):
        candidates = await candidate_query(user_id, workspace_id=workspace_id)
        if not candidates:
            return TaskDestinationPage(workspace_id=workspace_id, items=[])
        ids = await _declared_type_ids(candidates["context.track_id"]["$in"])
        items: list[TaskDestination] = []
        for type_id in ids:
            entry_type = await EntryType.find_one({"id": type_id})
            if entry_type is None:
                continue
            try:
                definition = await admit_destination(
                    user_id=user_id,
                    workspace_id=workspace_id,
                    track_id=entry_type.track_id,
                    entry_type_id=type_id,
                    native_user=True,
                )
            except (
                ResourceNotFoundError,
                InsufficientPermissionsError,
                BadRequestError,
            ):
                continue
            if len(items) == 50:
                return TaskDestinationPage(
                    workspace_id=workspace_id, items=items, truncated=True
                )
            items.append(
                TaskDestination(
                    track_id=definition.track.id,
                    track_title=definition.track.title,
                    entry_type_id=type_id,
                    entry_type_name=definition.entry_type.name,
                    due_date_mapped=definition.due_key is not None,
                    outcome_max_length=2000 if definition.outcome_key else 200,
                    initial_status=(
                        definition.semantics.tracking.status_map[
                            definition.semantics.tracking.initial_value
                        ]
                        if definition.semantics.tracking
                        else None
                    ),
                )
            )
        return TaskDestinationPage(workspace_id=workspace_id, items=items)


async def assert_no_duplicate(
    user_id: str, definition: TaskDefinition, outcome: str
) -> None:
    """Refuse only a currently readable task with the same normalized outcome."""
    wanted = normalize_outcome(outcome)
    async for entries in iter_user_accessible_entry_batches(
        user_id,
        definition.track.id,
        workspace_id=definition.track.workspace_id,
        candidate_query={"context.type_id": definition.entry_type.id},
        batch_size=100,
    ):
        for entry in entries:
            if (
                entry.status == "deleted"
                or normalize_outcome(
                    definition.outcome(entry.title, entry.custom_fields)
                )
                != wanted
            ):
                continue
            decision = await evaluate(
                subject=Subject(kind="human", id=user_id),
                action="entry.read",
                resource=Resource(
                    kind="entry", id=entry.id, scope=f"track:{definition.track.id}"
                ),
                _dry_run=True,
            )
            if decision.allowed:
                raise ResourceConflictError(
                    message="A visible task with this outcome already exists in the selected destination. Review or correct it instead of repeating capture."
                )


async def prepare_task(
    *,
    user_id: str,
    workspace_id: str,
    draft: TaskDraft,
    native_user: bool,
) -> dict[str, Any]:
    """Map the explicit draft to reviewed native Entry inputs without writing."""
    definition = await admit_destination(
        user_id=user_id,
        workspace_id=workspace_id,
        track_id=draft.track_id,
        entry_type_id=draft.entry_type_id,
        native_user=native_user,
    )
    if not definition.outcome_key and len(draft.outcome) > 200:
        raise BadRequestError(
            message="This task type uses its title as the outcome; use at most 200 characters"
        )
    fields: dict[str, Any] = {}
    if definition.outcome_key:
        fields[definition.outcome_key] = draft.outcome
    tracking = definition.semantics.tracking
    if tracking:
        fields[definition.key(tracking.status_field_id)] = tracking.initial_value
    due = draft.due_date.isoformat() if draft.due_date else None
    notes = draft.notes
    if due:
        if definition.due_key:
            fields[definition.due_key] = due
        else:
            notes = f"Requested deadline (not mapped by this task type): {due}" + (
                f"\n\n{notes}" if notes else ""
            )
    # Preserve other required schema inputs; the thin form never fabricates them.
    from app.agentive.tooling.stagers_filing import missing_create_inputs

    missing = await missing_create_inputs(
        definition.track, definition.entry_type, fields
    )
    if missing:
        raise BadRequestError(
            message="This task type requires additional fields; use its ordinary Entry editor. Missing: "
            + ", ".join(label for _, label in missing)
        )
    await assert_no_duplicate(user_id, definition, draft.outcome)
    return {
        "track_id": draft.track_id,
        "entry_type": draft.entry_type_id,
        "title": draft.outcome[:200],
        "body": notes,
        "fields": fields,
        "task_capture": {
            "fingerprint": definition.fingerprint,
            "outcome": draft.outcome,
            "due_date": due,
            "body_digest": hashlib.sha256(notes.encode()).hexdigest(),
            "native_user": native_user,
            "initial_status": (
                tracking.status_map[tracking.initial_value] if tracking else None
            ),
        },
        "track_title": definition.track.title,
        "type_name": definition.entry_type.name,
    }


async def assert_task_capture(
    *,
    user_id: str,
    track: Track,
    entry_type: EntryType,
    title: str,
    body: str,
    fields: dict,
    capture: dict,
) -> None:
    """Repeat the definition and duplicate guard inside the canonical write fence."""
    definition = await admit_destination(
        user_id=user_id,
        workspace_id=track.workspace_id,
        track_id=track.id,
        entry_type_id=entry_type.id,
        native_user=capture.get("native_user") is True,
    )
    if (
        definition.fingerprint != capture.get("fingerprint")
        or definition.outcome(title, fields) != capture.get("outcome")
        or (
            definition.semantics.tracking is not None
            and fields.get(
                definition.key(definition.semantics.tracking.status_field_id)
            )
            != definition.semantics.tracking.initial_value
        )
        or hashlib.sha256(body.encode()).hexdigest() != capture.get("body_digest")
        or (
            definition.due_key
            and (fields.get(definition.due_key) or None) != capture.get("due_date")
        )
    ):
        raise ResourceConflictError(
            message="The reviewed task definition or values changed. Prepare a fresh task."
        )
    tracking = definition.semantics.tracking
    if tracking:
        unrequested = (
            tracking.owner_field_id,
            tracking.project_field_id,
            tracking.blocker_field_id,
            definition.semantics.dependencies_field_id,
            (
                tracking.completion_evidence.relation_field_id
                if tracking.completion_evidence
                else None
            ),
        )
        if any(
            fields.get(definition.key(field_id)) for field_id in unrequested if field_id
        ):
            raise ResourceConflictError(
                message="This task type supplies additional tracking fields; review them using its ordinary Entry editor"
            )
    await assert_no_duplicate(user_id, definition, capture["outcome"])


async def apply_task_capture(*, user_id: str, workspace_id: str, payload: dict) -> dict:
    """Pass the reviewed task inputs through the canonical Entry writer."""
    capture = payload["task_capture"]
    definition = await admit_destination(
        user_id=user_id,
        workspace_id=workspace_id,
        track_id=payload["track_id"],
        entry_type_id=payload["entry_type"],
        native_user=capture.get("native_user") is True,
    )
    if definition.fingerprint != capture.get("fingerprint"):
        raise ResourceConflictError(
            message="The reviewed task definition changed. Prepare a fresh task."
        )
    from app.api.utils import export_node
    from app.services.entry_create import create_entry_in_track

    entry = await create_entry_in_track(
        track=definition.track,
        user_id=user_id,
        workspace_id=workspace_id,
        title=payload["title"],
        body=payload.get("body") or "",
        custom_fields=payload.get("fields") or {},
        entry_type=definition.entry_type,
        type_id=definition.entry_type.id,
        task_capture=capture,
    )
    return {
        "entry": await export_node(entry),
        "message": "Task recorded; no assignment or execution",
    }
