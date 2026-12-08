"""Bounded history candidate relevance; lexical hints never resolve identity."""

from types import SimpleNamespace

from app.services.relational_recall import (
    MAX_HISTORY_CHECKS,
    _diverse_history_candidates,
    _qualified_history_terms,
)
from app.services.working_memory import MemoryPointer


def test_qualifier_narrowing_requires_one_current_admitted_declared_project():
    """Only the already admitted project edge can supply removable terms."""
    group = {"candidate_entry_ids": ["n.Entry.task"], "ambiguous_identity": False}
    edge = {
        "source_id": "n.Entry.task",
        "role": "task_project_record",
        "target_title": "Harborlight initiative",
    }
    reader = SimpleNamespace(edges={("task", "project", "field"): edge})
    assert _qualified_history_terms("Harborlight venue brief", group, reader) == {
        "venue",
        "brief",
    }
    assert (
        _qualified_history_terms(
            "Harborlight venue brief", {**group, "ambiguous_identity": True}, reader
        )
        is None
    )
    assert (
        _qualified_history_terms(
            "Harborlight venue brief", group, SimpleNamespace(edges={})
        )
        is None
    )
    edge["role"] = "declared_relation"
    assert _qualified_history_terms("Harborlight venue brief", group, reader) is None


def test_repeated_pointer_signature_does_not_crowd_out_distinct_candidates():
    """At most twelve canonical reads; repeated signatures are retrieval hints only."""

    def pointer(i, words):
        return MemoryPointer(
            thread=f"n.ChatThread.{i}",
            message=f"n.ChatMessage.{i}",
            revision="a" * 64,
            occurred_at=f"2026-12-01T00:{i:02d}:00Z",
            kind="caller",
            terms=words,
        )

    pointers = [
        pointer(i, ["harborlight", "venue", "brief", "deadline", "current"])
        for i in range(2, 22)
    ]
    pointers += [
        pointer(0, ["harborlight", "venue", "brief", "promise", "12"]),
        pointer(1, ["venue", "brief", "corrected", "14"]),
    ]
    candidates = _diverse_history_candidates(
        pointers,
        {"harborlight", "venue", "brief"},
        {"venue", "brief"},
        "n.ChatMessage.21",
    )
    assert len(candidates) == MAX_HISTORY_CHECKS
    actual = {p.message: kind for p, _, kind in candidates}
    assert actual["n.ChatMessage.0"] == "exact_subject"
    assert actual["n.ChatMessage.1"] == "project_qualifier_omitted"
    assert "n.ChatMessage.21" not in actual
