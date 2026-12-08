"""Current source-grounded task relationships and evidence, not execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from jvspatial.core.context import get_default_context

from app.contracts.task_semantics import TaskTracking
from app.models.edges import REFERENCES
from app.models.nodes import App, Entry
from app.schemas.policy import Resource, Subject
from app.schemas.tasks import TaskDependency, TaskSource, TaskTrackingView
from app.services.goal_evidence import _field_key, _published_fields
from app.services.policy_engine import evaluate
from app.services.query_boundary import decide_app
from app.services.resident_assignment import published_task_snapshot
from app.services.resource_location import ACTIVE_APP_STATES, locate_resource

MAX_DEPENDENCIES = 8


@dataclass(frozen=True)
class AdmittedSource:
    entry: Entry
    app_id: str

    def link(self) -> TaskSource:
        return TaskSource(
            entry_id=self.entry.id,
            title=str(self.entry.title or "")[:200],
            href=f"/entries/{quote(self.entry.id, safe='')}",
            revision=self.entry.record_revision,
        )


async def read_task_source(
    user_id: str, workspace_id: str, entry_id: str, *, native_user: bool
) -> AdmittedSource | None:
    """Point-read a canonical Entry using the ordinary current audience."""
    records: dict[str, dict] = {}
    location = await locate_resource(
        "entry", entry_id, allowed_app_states=ACTIVE_APP_STATES, records_out=records
    )
    if location is None or location.workspace_id != workspace_id:
        return None
    app = await App.get(location.app_id) if location.app_id else None
    if (location.app_id and app is None) or not decide_app(
        app, native_user=native_user
    ).allowed:
        return None
    decision = await evaluate(
        subject=Subject(kind="human", id=user_id),
        action="entry.read",
        resource=Resource(
            kind="entry", id=entry_id, scope=f"track:{location.track_id}"
        ),
        _dry_run=True,
    )
    if not decision.allowed or entry_id not in records:
        return None
    entry = await get_default_context()._deserialize_entity(Entry, records[entry_id])
    if entry is None or entry.status in {"archived", "deleted"}:
        return None
    return AdmittedSource(entry, location.app_id or "")


class TrackingReader:
    """Bounded direct hops. Unreadable/malformed links are unknown, never leaked."""

    def __init__(self, user_id: str, workspace_id: str, *, native_user: bool):
        self.user_id = user_id
        self.workspace_id = workspace_id
        self.native_user = native_user
        self.sources: dict[str, AdmittedSource] = {}
        self._cache: dict[str, AdmittedSource | None] = {}

    async def linked(
        self, entry: Entry, snapshot: dict, field_id: str | None, value: Any
    ) -> AdmittedSource | None:
        if not field_id or not isinstance(value, str) or not value or value == entry.id:
            return None
        key = snapshot.get("relation_keys", {}).get(field_id)
        if not key:
            return None
        edges = await get_default_context().find_edges_between(
            entry.id, value, edge_class=REFERENCES
        )
        if sum(edge.field_key == key for edge in edges) != 1:
            return None
        if value not in self._cache:
            self._cache[value] = await read_task_source(
                self.user_id, self.workspace_id, value, native_user=self.native_user
            )
        source = self._cache[value]
        if source is not None:
            self.sources[value] = source
        return source

    async def completion(
        self, entry: Entry, snapshot: dict
    ) -> tuple[str, TaskSource | None, bool]:
        """Verdict, authorized supporting link, and whether the criterion is known."""
        if snapshot.get("domain_status") != "completed":
            return "not_claimed", None, False
        tracking = TaskTracking.model_validate(snapshot["tracking"])
        criterion = tracking.completion_evidence
        if not criterion:
            return "unverified", None, False
        source = await self.linked(
            entry, snapshot, criterion.relation_field_id, snapshot.get("evidence")
        )
        if source is None:
            return "unverified", None, False
        schema = await _published_fields(source.entry)
        expected = criterion.equals
        field_type = {bool: "boolean", int: "number", str: "text"}[type(expected)]
        key = (
            _field_key(schema, criterion.source_field_id, field_type)
            if schema
            else None
        )
        actual = source.entry.custom_fields.get(key) if key else None
        known = key is not None and type(actual) is type(expected)
        verified = known and actual == expected
        return ("verified" if verified else "unverified"), source.link(), known

    async def relation(
        self, entry: Entry, snapshot: dict, field_id: str | None, value: Any
    ) -> tuple[str, TaskSource | None]:
        if field_id is None:
            return "unmapped", None
        if value is None or value == "":
            return "unset", None
        source = await self.linked(entry, snapshot, field_id, value)
        return ("linked", source.link()) if source else ("unavailable", None)

    async def project(self, entry: Entry, snapshot: dict) -> TaskTrackingView | None:
        raw = snapshot.get("tracking")
        if not raw:
            return None
        tracking = TaskTracking.model_validate(raw)
        owner_state, owner = await self.relation(
            entry, snapshot, tracking.owner_field_id, snapshot.get("owner")
        )
        project_state, project = await self.relation(
            entry, snapshot, tracking.project_field_id, snapshot.get("project")
        )
        completion, evidence, _ = await self.completion(entry, snapshot)
        blocker = snapshot.get("blocker")
        dependencies = []
        dependency_state = "unmapped"
        dependency_id = snapshot.get("dependency_field_id")
        value = snapshot.get("dependencies")
        if dependency_id:
            if value is None or value == "" or value == []:
                dependency_state = "none"
            else:
                values = value if isinstance(value, list) else [value]
                unknown = len(values) > MAX_DEPENDENCIES
                unresolved = False
                seen = set()
                for target in values[:MAX_DEPENDENCIES]:
                    if not isinstance(target, str) or target in seen:
                        unknown = True
                        continue
                    seen.add(target)
                    source = await self.linked(entry, snapshot, dependency_id, target)
                    if source is None:
                        unknown = True
                        continue
                    child = await published_task_snapshot(
                        source.entry.id,
                        source.entry.track_id,
                        {
                            "type_id": source.entry.type_id,
                            "title": source.entry.title,
                            "custom_fields": source.entry.custom_fields,
                        },
                    )
                    state = child.get("domain_status") if child else None
                    verification = "not_claimed"
                    criterion_known = False
                    if child:
                        verification, _, criterion_known = await self.completion(
                            source.entry, child
                        )
                        if verification == "verified" and (
                            child.get("dependencies") or child.get("blocker")
                        ):
                            # Do not infer transitive dependency clearance or recur.
                            verification = "unverified"
                            criterion_known = False
                    dependencies.append(
                        TaskDependency(
                            source=source.link(), status=state, completion=verification
                        )
                    )
                    if not state or (
                        state == "completed"
                        and verification != "verified"
                        and not criterion_known
                    ):
                        unknown = True
                    elif verification != "verified":
                        unresolved = True
                dependency_state = (
                    "blocked" if unresolved else "unknown" if unknown else "clear"
                )
                if unknown and unresolved:
                    # We know an outstanding dependency, but coverage is incomplete.
                    # Keep the known blocker and explicitly report the missing coverage.
                    dependency_state = "unknown"
        if completion == "verified" and (
            dependency_state not in {"unmapped", "none", "clear"}
            or (isinstance(blocker, str) and blocker.strip())
        ):
            completion = "unverified"
        return TaskTrackingView(
            status=snapshot.get("domain_status"),
            owner_state=owner_state,
            owner=owner,
            project_state=project_state,
            project=project,
            blocker=(
                blocker[:512] if isinstance(blocker, str) and blocker.strip() else None
            ),
            dependency_state=dependency_state,
            dependencies=dependencies,
            completion=completion,
            evidence=evidence,
        )
