"""Bounded native recall: authorized historical quotations and current Entry relations.

A lexical match selects candidates, not identity. Only current declared relation
fields with a corresponding canonical REFERENCES edge establish relationships.
No inferred relationships, mutations, commands, or new memory store.
"""

from __future__ import annotations

import asyncio
import json
from collections import deque
from types import SimpleNamespace
from typing import Any

from jvspatial.core.context import get_default_context

from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.contracts.task_semantics import validate_task_semantics
from app.models.edges import REFERENCES
from app.models.nodes import ChatThread, Entry
from app.services import working_memory as memory
from app.services.agent_scope import current_chat_thread_id, current_scope_workspace_id
from app.services.chat_history_authority import chat_history_workspace
from app.services.entry_access_projection import candidate_query, merge_queries
from app.services.goal_evidence import _published_fields
from app.services.release_admission import release_admission
from app.services.resident_assignment import published_task_snapshot
from app.services.retrieval.keyword_match import keyword_candidate_query
from app.services.task_tracking import AdmittedSource, TrackingReader, read_task_source
from app.services.workspace_governance import ordinary_authority_only

MAX_SUBJECTS = 3
MAX_CANDIDATES = 20
MAX_SEEDS = 2
MAX_NODES = 10
MAX_EDGE_CANDIDATES = 10
MAX_EDGES = 8
MAX_HOPS = 2
MAX_TASKS = 4
MAX_QUOTE = 480
MAX_RESPONSE_BYTES = 12000
RELATION_READINGS = {
    "declared_relation": "Source's declared field points to target (no inferred role).",
    "task_owner_record": "Source task declares target as its owner record.",
    "task_project_record": "Source task declares target as its project record.",
    "task_dependency": "Source task directly depends on target Entry.",
    "task_evidence_record": "Source task links target as supporting evidence; the link alone does not establish completion.",
}


def _subjects(values: Any) -> list[str]:
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_SUBJECTS:
        raise BadRequestError(message="Supply one to three distinctive subject phrases")
    result: list[str] = []
    for value in values:
        if (
            not isinstance(value, str)
            or not 0 < len(value.strip()) <= 120
            or not memory._terms(value)
        ):
            raise BadRequestError(
                message="Use distinctive subject words, at most 120 characters each"
            )
        value = value.strip()
        if value.casefold() not in {phrase.casefold() for phrase in result}:
            result.append(value)
    return result


async def _bound_scope(user_id: str) -> tuple[memory.MemoryScope, str]:
    capture = memory.active_capture.get()
    workspace = current_scope_workspace_id.get()
    thread_id = current_chat_thread_id.get()
    if (
        not capture
        or capture.principal != user_id
        or capture.workspace != workspace
        or capture.thread != thread_id
    ):
        raise InsufficientPermissionsError(
            message="Relational recall requires a bound native user conversation"
        )
    thread = await ChatThread.get(thread_id)
    if (
        not thread
        or thread.user_id != user_id
        or thread.workspace_id != workspace
        or thread.archived
        or thread.provider_id != "integral_native"
        or thread.agent_profile_key
        or (thread.provider_session_id or "").startswith(("wa:", "web:", "pkg:"))
        or await chat_history_workspace(user_id, thread_id) != workspace
    ):
        raise InsufficientPermissionsError(
            message="Relational recall requires a bound native user conversation"
        )
    return memory.MemoryScope(user_id, workspace), capture.accepted_message


def _excerpt(text: str, wanted: set[str]) -> tuple[str, bool]:
    if len(text) <= MAX_QUOTE:
        return text, False
    # Exact substring, never a generated summary. Centre near the first
    # distinctive matched word where possible, and disclose excerpting.
    folded = text.casefold()
    positions = [p for word in wanted if (p := folded.find(word)) >= 0]
    start = max(0, min(positions) - 80) if positions else 0
    start = min(start, max(0, len(text) - MAX_QUOTE))
    return text[start : start + MAX_QUOTE], True


MAX_HISTORY_CHECKS = 12


def _qualified_history_terms(
    subject: str, group: dict, reader: "CurrentRelations"
) -> set[str] | None:
    """Only a unique admitted task and its declared project may narrow a query.

    The resulting phrase selects historical quotations, never identity or
    current facts. No qualifier is removed for ambiguous or withheld records.
    """
    ids = group["candidate_entry_ids"]
    if group["ambiguous_identity"] or len(ids) != 1:
        return None
    wanted = set(memory._terms(subject))
    projects = [
        edge
        for edge in reader.edges.values()
        if edge["source_id"] == ids[0] and edge["role"] == "task_project_record"
    ]
    if len(projects) != 1:
        return None
    project_words = set(memory._terms(projects[0]["target_title"]))
    narrower = wanted - project_words
    return narrower if 2 <= len(narrower) < len(wanted) else None


def _diverse_history_candidates(
    pointers: list[memory.MemoryPointer],
    wanted: set[str],
    alternate: set[str] | None,
    exclude: str,
) -> list[tuple[memory.MemoryPointer, set[str], str]]:
    """Rank the bounded encrypted hints; diversify before canonical verification.

    A repeated term signature is NOT identity or an exact duplicate. Keep its
    additional candidates in a second pass if space remains; verify text before
    deduplicating anything in the returned historical quotations.
    """
    ranked = []
    for pointer in pointers:
        if pointer.kind != "caller" or pointer.message == exclude:
            continue
        if memory._matches(wanted, pointer.terms):
            terms, kind = wanted, "exact_subject"
        elif alternate and memory._matches(alternate, pointer.terms):
            terms, kind = alternate, "project_qualifier_omitted"
        else:
            continue
        signature = tuple(sorted(set(pointer.terms)))
        density = len(terms & set(pointer.terms)) / max(1, len(signature))
        ranked.append(
            (
                density,
                pointer.occurred_at,
                pointer.message,
                signature,
                pointer,
                terms,
                kind,
            )
        )
    ranked.sort(key=lambda row: row[:3], reverse=True)
    # Round-robin across distinct signatures, including old compact statements
    # before flooding the bounded candidate window with repeated questions.
    groups: dict[tuple[str, ...], deque[tuple[memory.MemoryPointer, set[str], str]]] = (
        {}
    )
    for _, _, _, signature, pointer, terms, kind in ranked:
        groups.setdefault(signature, deque()).append((pointer, terms, kind))
    candidates: list[tuple[memory.MemoryPointer, set[str], str]] = []
    while groups and len(candidates) < MAX_HISTORY_CHECKS:
        for signature, rows in list(groups.items()):
            candidates.append(rows.popleft())
            if not rows:
                del groups[signature]
            if len(candidates) >= MAX_HISTORY_CHECKS:
                break
    return candidates


async def _history(
    scope: memory.MemoryScope,
    subject: str,
    pointers: list[memory.MemoryPointer],
    exclude: str,
    alternate: set[str] | None = None,
) -> tuple[list[dict], str]:
    wanted = set(memory._terms(subject))
    candidates = _diverse_history_candidates(pointers, wanted, alternate, exclude)
    statements = []
    for pointer, terms, kind in candidates:
        verified = await memory._verified_statements(
            scope,
            terms,
            [pointer],
            candidate_limit=1,
            result_limit=1,
            source_links=True,
        )
        for statement in verified:
            statements.append((statement, terms, kind))
    coverage = "bounded_index"
    if not statements:
        coverage = "bounded_recent_recovery"
        try:
            async with asyncio.timeout(2):
                recovered = await memory._legacy_candidates(scope, wanted, exclude)
                verified = await memory._verified_statements(
                    scope,
                    wanted,
                    sorted(recovered, key=lambda p: p.occurred_at, reverse=True),
                    candidate_limit=4,
                    result_limit=4,
                    source_links=True,
                )
                statements = [
                    (statement, wanted, "exact_subject") for statement in verified
                ]
        except TimeoutError:
            coverage = "recovery_timeout"

    def relevance(row):
        statement, terms, _ = row
        actual = set(memory._terms(statement["text"]))
        return (
            "?" not in statement["text"],
            len(terms & actual) / max(1, len(actual)),
            statement["date"],
        )

    unique = []
    seen = set()
    for row in sorted(statements, key=relevance, reverse=True):
        key = " ".join(row[0]["text"].split())
        if key not in seen:
            seen.add(key)
            unique.append(row)
    selected = unique[:2]
    # If both literal and qualifier-omitted statement-shaped evidence exists,
    # preserve one of each within the same two-quotation budget. This is a
    # relevance hint, not a claim that either statement is true or corrective.
    if alternate:
        exact = next(
            (
                row
                for row in unique
                if row[2] == "exact_subject" and "?" not in row[0]["text"]
            ),
            None,
        )
        narrower = next(
            (
                row
                for row in unique
                if row[2] == "project_qualifier_omitted" and "?" not in row[0]["text"]
            ),
            None,
        )
        if exact and narrower:
            selected = [exact, narrower]
    output = []
    for statement, terms, kind in selected:
        quote, truncated = _excerpt(statement["text"], terms)
        output.append(
            {
                "date": statement["date"],
                "quote": quote,
                "excerpt": truncated,
                "href": statement["href"],
                "match": kind,
            }
        )
    return output, coverage


class CurrentRelations:
    """One bounded read traversal in the admitted workspace; no cached authority."""

    def __init__(self, scope: memory.MemoryScope):
        self.scope = scope
        self.sources: dict[str, AdmittedSource | None] = {}
        self.schemas: dict[str, dict | None] = {}
        self.nodes: dict[str, AdmittedSource] = {}
        self.edges: dict[tuple[str, str, str], dict] = {}
        self.proof_sources: list[AdmittedSource] = []
        self.db = get_default_context().database

    async def admit(self, entry_id: str) -> AdmittedSource | None:
        if entry_id not in self.sources:
            self.sources[entry_id] = await read_task_source(
                self.scope.principal,
                self.scope.workspace,
                entry_id,
                native_user=False,
            )
        return self.sources[entry_id]

    async def schema(self, source: AdmittedSource) -> dict | None:
        entry_id = source.entry.id
        if entry_id not in self.schemas:
            self.schemas[entry_id] = await _published_fields(source.entry)
        return self.schemas[entry_id]

    async def seeds(
        self, subject: str, selector: dict
    ) -> tuple[list[AdmittedSource], bool]:
        wanted = set(memory._terms(subject))
        prefilter = await asyncio.to_thread(keyword_candidate_query, subject)
        # Candidate matching is title-only; don't fill the bounded window with
        # unrelated records that merely mention a name in their body.
        title_clauses = [
            clause for clause in prefilter.get("$or", []) if "context.title" in clause
        ]
        if len(title_clauses) != 1:
            return [], False
        prefilter = title_clauses[0]
        rows = await self.db.find(
            "node",
            merge_queries(
                selector,
                {"entity": Entry._entity_name(), "context.status": "active"},
                prefilter,
            ),
            limit=MAX_CANDIDATES,
            sort=[("context.updated_at", -1), ("id", 1)],
        )
        admitted = []
        for row in rows:
            # The raw row is a bounded candidate. Only title match on the
            # re-admitted canonical record resolves a subject candidate.
            title = (row.get("context") or {}).get("title")
            if not isinstance(title, str) or not memory._matches(
                wanted, memory._terms(title)
            ):
                continue
            source = await self.admit(row["id"])
            if source is None or not memory._matches(
                wanted, memory._terms(source.entry.title or "")
            ):
                continue
            admitted.append(source)
            if len(admitted) > MAX_SEEDS:
                break
        return admitted[:MAX_SEEDS], len(admitted) > 1

    async def subject_seeds(
        self, subject: str, selector: dict
    ) -> tuple[list[AdmittedSource], bool, str | None]:
        """A deadline facet can select a task, never invent a title or identity."""
        matches, ambiguous = await self.seeds(subject, selector)
        if matches or ambiguous:
            return matches, ambiguous, None
        words = memory._terms(subject)
        remaining = [word for word in words if word != "deadline"]
        if "deadline" not in words or len(remaining) < 2:
            return [], False, None
        # At most one additional exact title search, only after the normal
        # admitted title search misses. Never narrow an ambiguous result.
        title_phrase = " ".join(remaining)
        narrowed, ambiguous = await self.seeds(title_phrase, selector)
        if ambiguous or len(narrowed) != 1:
            return [], False, None
        schema = await self.schema(narrowed[0])
        fields = (schema or {}).get("fields")
        if not isinstance(fields, list) or any(not isinstance(f, dict) for f in fields):
            return [], False, None
        try:
            semantics = validate_task_semantics(schema.get("task_semantics"), fields)
        except (ValueError, TypeError):
            return [], False, None
        if not semantics or not semantics.due_date_field_id:
            return [], False, None
        return narrowed, False, title_phrase

    async def relation(
        self, source: AdmittedSource, target: AdmittedSource, field_key: str
    ) -> dict | None:
        schema = await self.schema(source)
        if not schema:
            return None
        fields = schema.get("fields")
        if not isinstance(fields, list):
            return None
        matches = [
            f for f in fields if isinstance(f, dict) and f.get("key") == field_key
        ]
        if len(matches) != 1:
            return None
        field = matches[0]
        relation = field.get("relation")
        field_id = field.get("id")
        if (
            field.get("type") != "relation"
            or not isinstance(relation, dict)
            or relation.get("target") != "entry"
            or not isinstance(field_id, str)
            or not field_id
            or len(field_id) > 200
        ):
            return None
        if sum(isinstance(f, dict) and f.get("id") == field_id for f in fields) != 1:
            return None
        value = source.entry.custom_fields.get(field_key)
        if relation.get("many"):
            if not isinstance(value, list) or value.count(target.entry.id) != 1:
                return None
        elif value != target.entry.id:
            return None
        edges = await get_default_context().find_edges_between(
            source.entry.id,
            target.entry.id,
            edge_class=REFERENCES,
        )
        if sum(edge.field_key == field_key for edge in edges) != 1:
            return None
        role = "declared_relation"
        try:
            semantics = validate_task_semantics(schema.get("task_semantics"), fields)
        except (ValueError, TypeError):
            semantics = None
        if semantics:
            if semantics.dependencies_field_id == field_id:
                role = "task_dependency"
            tracking = semantics.tracking
            if tracking:
                if tracking.owner_field_id == field_id:
                    role = "task_owner_record"
                elif tracking.project_field_id == field_id:
                    role = "task_project_record"
                elif (
                    tracking.completion_evidence
                    and tracking.completion_evidence.relation_field_id == field_id
                ):
                    role = "task_evidence_record"
        return {
            "source_id": source.entry.id,
            "source_title": source.link().title[:120],
            "source_href": source.link().href,
            "target_id": target.entry.id,
            "target_title": target.link().title[:120],
            "target_href": target.link().href,
            "field_id": field_id,
            "label": str(field.get("label") or field_key)[:80],
            "role": role,
            "reading": RELATION_READINGS[role],
        }

    async def walk(self, seeds: list[AdmittedSource]) -> None:
        queue: deque[tuple[AdmittedSource, int]] = deque()
        for seed in seeds:
            if seed.entry.id not in self.nodes and len(self.nodes) < MAX_NODES:
                self.nodes[seed.entry.id] = seed
                queue.append((seed, 0))
        walked = set()
        while queue and len(self.edges) < MAX_EDGES:
            current, depth = queue.popleft()
            current_id = current.entry.id
            if depth >= MAX_HOPS or current_id in walked:
                continue
            walked.add(current_id)
            raw_edges = await self.db.find(
                "edge",
                {
                    "entity": REFERENCES.__name__,
                    "$or": [{"source": current_id}, {"target": current_id}],
                },
                limit=MAX_EDGE_CANDIDATES,
                sort=[("id", 1)],
            )
            for raw in raw_edges:
                sid, tid = raw.get("source"), raw.get("target")
                key = (raw.get("context") or {}).get("field_key")
                if (
                    not isinstance(sid, str)
                    or not isinstance(tid, str)
                    or sid == tid
                    or not isinstance(key, str)
                ):
                    continue
                if current_id not in (sid, tid):
                    continue
                other_id = tid if sid == current_id else sid
                if other_id not in self.nodes and len(self.nodes) >= MAX_NODES:
                    continue
                other = await self.admit(other_id)
                if other is None:
                    continue
                source, target = (
                    (current, other) if sid == current_id else (other, current)
                )
                edge = await self.relation(source, target, key)
                if edge is None:
                    continue
                identity = (sid, tid, edge["field_id"])
                if identity not in self.edges:
                    self.edges[identity] = edge
                if other_id not in self.nodes:
                    self.nodes[other_id] = other
                    queue.append((other, depth + 1))
                if len(self.edges) >= MAX_EDGES:
                    break

    async def task_summaries(self) -> list[dict]:
        tasks = []
        for source in self.nodes.values():
            entry = source.entry
            snapshot = await published_task_snapshot(
                entry.id,
                entry.track_id,
                {
                    "type_id": entry.type_id,
                    "title": entry.title,
                    "custom_fields": entry.custom_fields,
                },
            )
            if not snapshot:
                continue
            tracker = TrackingReader(
                self.scope.principal,
                self.scope.workspace,
                native_user=False,
            )
            tracking = await tracker.project(entry, snapshot)
            self.proof_sources.extend(tracker.sources.values())
            tasks.append(
                {
                    "entry_id": entry.id,
                    "href": source.link().href,
                    "outcome": snapshot["outcome"][:300],
                    "due_date": (
                        snapshot["due_date"]
                        if isinstance(snapshot["due_date"], str)
                        else None
                    ),
                    "domain_status": tracking.status if tracking else None,
                    "completion": tracking.completion if tracking else "not_claimed",
                    "completion_evidence": (
                        {
                            **tracking.evidence.model_dump(),
                            "title": tracking.evidence.title[:120],
                        }
                        if tracking and tracking.evidence
                        else None
                    ),
                    "dependency_state": (
                        tracking.dependency_state if tracking else "unmapped"
                    ),
                    "blocker": (
                        tracking.blocker[:200]
                        if tracking and tracking.blocker
                        else None
                    ),
                }
            )
            if len(tasks) >= MAX_TASKS:
                break
        return tasks

    async def unchanged(self) -> bool:
        """Do not release a mixed-revision answer if a read source changed."""
        for source in [*self.proof_sources, *self.nodes.values()]:
            fresh = await read_task_source(
                self.scope.principal,
                self.scope.workspace,
                source.entry.id,
                native_user=False,
            )
            if (
                fresh is None
                or fresh.entry.record_revision != source.entry.record_revision
                or fresh.entry.schema_revision != source.entry.schema_revision
                or fresh.app_id != source.app_id
            ):
                return False
            if (
                source.entry.id in self.schemas
                and await _published_fields(fresh.entry)
                != self.schemas[source.entry.id]
            ):
                return False
        return True

    def remember(self, subjects: list[str]) -> None:
        # Existing turn-local capture only; scope and record revision are
        # subsequently revalidated by the same working-memory read path.
        for source in self.nodes.values():
            if source.app_id:
                memory.capture_retrieved_evidence(
                    SimpleNamespace(
                        user_id=self.scope.principal,
                        workspace_id=self.scope.workspace,
                        app_id=source.app_id,
                    ),
                    [
                        SimpleNamespace(
                            entry_id=source.entry.id,
                            source_revision=source.entry.record_revision,
                            title=source.entry.title,
                        )
                    ],
                    query=" ".join(subjects),
                )


async def recall_relationships_for_dispatch(
    *, user_id: str, subjects: list[str], presentation: str = "report"
) -> dict:
    """Explicit bounded native read of historical quotes and current graph links."""
    if presentation not in {"report", "context"}:
        raise BadRequestError(message="Choose report or context presentation")
    phrases = _subjects(subjects)
    scope, accepted = await _bound_scope(user_id)
    try:
        async with (
            asyncio.timeout(10),
            release_admission(scope.principal, scope.workspace),
        ):
            if not await memory._admit_scope(scope):
                raise InsufficientPermissionsError(
                    message="Current workspace unavailable"
                )
            # An unavailable encrypted index does not block canonical current reads.
            try:
                _, pointers = await memory.MemoryIndex(scope).read()
            except Exception:
                pointers = []
            subjects_view = []
            seeds = []
            with ordinary_authority_only():
                selector = await candidate_query(
                    scope.principal, workspace_id=scope.workspace
                )
                reader = CurrentRelations(scope)
                for subject in phrases:
                    matches, ambiguous, matched_subject = (
                        await reader.subject_seeds(subject, selector)
                        if selector
                        else ([], False, None)
                    )
                    seeds.extend(matches)
                    subjects_view.append(
                        {
                            "subject": subject,
                            "candidate_entry_ids": [
                                source.entry.id for source in matches
                            ],
                            "candidate_links": [
                                {
                                    "title": source.link().title[:120],
                                    "href": source.link().href,
                                }
                                for source in matches
                            ],
                            "ambiguous_identity": ambiguous,
                            **(
                                {"matched_subject": matched_subject}
                                if matched_subject
                                else {}
                            ),
                        }
                    )
                await reader.walk(seeds)
                for group in subjects_view:
                    alternate = _qualified_history_terms(
                        group["subject"], group, reader
                    )
                    quotes, historical_coverage = await _history(
                        scope, group["subject"], pointers, accepted, alternate
                    )
                    group["historical_statements"] = quotes
                    group["historical_coverage"] = historical_coverage
                tasks = await reader.task_summaries()
                records = [
                    {**source.link().model_dump(), "title": source.link().title[:120]}
                    for source in reader.nodes.values()
                ]
                if not await reader.unchanged():
                    return _unavailable(
                        "changed_during_read",
                        "A current source changed during recall. Retry a fresh scoped read.",
                    )
                result = {
                    "coverage": "bounded_lexical_history_and_current_graph",
                    "complete": False,
                    "subjects": subjects_view,
                    "records": records,
                    "relationships": list(reader.edges.values()),
                    "tasks": tasks,
                    "note": (
                        "Historical quotations are not current facts or approval. A qualifier-omitted quotation is an alternative lexical match, not proof of identity or project membership. A matched_subject omits only the deadline facet after an exact-title miss and an admitted unique task with published due-date semantics; it is not a guessed identity. A shared name is not a relationship; ambiguous candidates remain distinct. "
                        "Only listed current declared field links are established. A missing match or link is not proof of absence; the search is bounded to two relation hops and workspace-authored readable records. "
                        "Read each edge from source to target using its reading, not in reverse. A task's project and evidence are distinct. "
                        "Cite source_href, target_href, task href or historical href as Markdown links; never naked internal IDs. "
                        "Use current task/declared App reads for details; no task execution or assignment authority."
                    ),
                }
                if (
                    len(json.dumps(result, ensure_ascii=False).encode("utf-8"))
                    > MAX_RESPONSE_BYTES
                ):
                    return _unavailable(
                        "budget_exceeded",
                        "The bounded evidence result exceeded its size budget; use narrower subject phrases.",
                    )
                reader.remember(phrases)
                return result
    except TimeoutError:
        return _unavailable(
            "timeout",
            "Bounded recall timed out. Use narrower subject phrases or a current authorized record read; no fact is established.",
        )


def _unavailable(coverage: str, note: str) -> dict:
    return {
        "coverage": coverage,
        "complete": False,
        "subjects": [],
        "records": [],
        "relationships": [],
        "tasks": [],
        "note": note,
    }
