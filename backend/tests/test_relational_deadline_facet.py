"""Deadline facet recovery is bounded, title-first, and schema-governed."""

from types import SimpleNamespace

import pytest

from app.services.relational_recall import CurrentRelations


@pytest.mark.asyncio
async def test_deadline_facet_requires_unique_admitted_due_date_task():
    """A literal title wins; no ambiguous/unmapped candidate is selected."""
    candidate = SimpleNamespace()
    other = SimpleNamespace()
    attempts = []
    exact = []
    narrowed = [candidate]
    ambiguous = False
    schema = {
        "fields": [{"id": "due-id", "key": "by_day", "type": "date"}],
        "task_semantics": {
            "version": 1,
            "outcome": {"source": "title"},
            "due_date_field_id": "due-id",
        },
    }

    async def seeds(subject, selector):
        assert selector == {"scope": "admitted"}
        attempts.append(subject)
        if subject.endswith("deadline"):
            return exact, False
        return narrowed, ambiguous

    async def published(source):
        assert source is candidate
        return schema

    reader = SimpleNamespace(seeds=seeds, schema=published)
    selector = {"scope": "admitted"}
    result = await CurrentRelations.subject_seeds(
        reader, "Harborlight venue brief deadline", selector
    )
    assert result == ([candidate], False, "harborlight venue brief")
    assert attempts == ["Harborlight venue brief deadline", "harborlight venue brief"]
    exact.append(other)
    attempts.clear()
    assert await CurrentRelations.subject_seeds(
        reader, "Harborlight venue brief deadline", selector
    ) == ([other], False, None)
    assert len(attempts) == 1
    exact.clear()
    ambiguous = True
    assert await CurrentRelations.subject_seeds(
        reader, "Harborlight venue brief deadline", selector
    ) == ([], False, None)
    ambiguous = False
    schema["task_semantics"]["due_date_field_id"] = None
    assert await CurrentRelations.subject_seeds(
        reader, "Harborlight venue brief deadline", selector
    ) == ([], False, None)
