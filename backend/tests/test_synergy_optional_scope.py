"""Verify the signed workspace scope and opt-in policy."""

import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.synergy import Policy
from app.services import synergy_workspace as sw
from app.services.synergy_observer import Grant
from app.services.workspace_feature_admission import ProviderAdmission, ReviewedProvider


@pytest.mark.asyncio
async def test_optional_review_matches_current_durable_policy_and_consent(monkeypatch):
    """Recheck admission, member consent and active version together."""
    policy = Policy(enabled=True, chat=True, needs=True, offers=True, suggest=True)
    g = Grant(
        workspace="w",
        app="app",
        slug="synergy",
        principal="owner",
        purpose=policy.purpose,
        needs="needs",
        offers="offers",
        need_type="need",
        offer_type="offer",
        write_to="",
        recipient="owner",
        epoch="e1",
        expires=time.time() + 600,
        destination="native_chat",
        actor="agent",
        profile_version="2",
        policy=policy,
    )
    provider = ReviewedProvider("synergy", "synergy")
    identity = ProviderAdmission("w", "app", "d", "m", "l", "a", provider)
    host = sw.Workspace(
        g,
        SimpleNamespace(_identifier=lambda *args: "review"),
        "entry",
        admission=identity,
    )
    app = SimpleNamespace(
        owner_user_id="owner",
        updated_at="e1",
        settings={"synergy_enabled": True, "policy": policy.model_dump()},
    )
    host._app = AsyncMock(return_value=app)
    monkeypatch.setattr(
        sw, "get_user_node", AsyncMock(return_value=SimpleNamespace(id="owner"))
    )
    monkeypatch.setattr(sw, "valid_actor", AsyncMock(return_value=True))
    monkeypatch.setattr(sw, "can_access_workspace", AsyncMock(return_value="owner"))
    monkeypatch.setattr(
        sw,
        "get_default_context",
        lambda: SimpleNamespace(
            _evict_from_cache=AsyncMock(),
        ),
    )
    receipt = SimpleNamespace(
        goal_ref=None,
        workspace="w",
        installed="app",
        binding=host.scope(),
        reviewer="owner",
        actor="agent",
        revision="2",
        epoch="e1",
        expires=time.time() + 600,
        reviewed_policy=policy.model_dump(),
    )
    monkeypatch.setattr(sw.Activation, "get", AsyncMock(return_value=receipt))
    destination = AsyncMock(return_value=True)
    monkeypatch.setattr(sw.notices, "destination", destination)

    async def admit(scope, verify):
        assert scope.admission == identity
        return await verify(scope)

    monkeypatch.setattr(sw.feature_lifecycle.lifecycle, "admit_reviewed_scope", admit)
    assert await host._current_optional_review(g)
    receipt.goal_ref = {"id": "unexpected", "version": "other"}
    assert not await host._current_optional_review(g)
    receipt.goal_ref = None
    destination.return_value = False
    assert not await host._current_optional_review(g)
    destination.return_value = True
    receipt.reviewed_policy = {}
    assert not await host._current_optional_review(g)
    receipt.reviewed_policy = policy.model_dump()
    app.updated_at = "e2"
    assert not await host._current_optional_review(g)
    with pytest.raises(ValueError):
        sw.Workspace(
            replace(g, operations=("publish",)), object(), "entry", admission=identity
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"public_alias_review": "other-model"},
        {"public_alias_review": "deepseek-v4.1-flash"},
        {
            "public_alias_review": "deepseek-v4.1-flash",
            "aliases": {"a": "b", "c": "b", "d": "b"},
        },
        {
            "public_alias_review": "deepseek-v4.1-flash",
            "aliases": {"a": "b"},
            "private_operations": ["flag"],
        },
        {"private_operations": ["send"]},
        {"private_operations": ["reserve", "reserve"]},
        {"additional_requests": ["first"]},
        {"additional_requests": ["a", "b", "c", "d"]},
        {"aliases": {"a": "b", "b": "a"}},
        {"aliases": {"a": " a"}},
        {"purpose": "unknown"},
        {"purpose": "new.v1"},
        {"purpose": "operations.v1", "relation": {}},
        {"external": True},
    ],
)
def test_invalid_signed_plan(changes):
    """Reject unsafe or ambiguous customizations before starting any observer."""
    from app.services.synergy_provider import Scope

    plan = {
        "workspace": "w",
        "app": "a",
        "owner": "owner",
        "actor": "actor",
        "actor_revision": "1",
        "artifact": "signed",
        "definition": "v1",
        "needs": "n",
        "offers": "o",
        "need_type": "nt",
        "offer_type": "ot",
        "objective": "obj",
        "objective_revision": "1",
        "anchor": "first",
        "chat_thread": "t",
        "chat_title": "Private",
        "expires": time.time() + 100,
    }
    valid = Scope.model_validate(plan)
    assert valid.private_operations == [] and valid.additional_requests == []
    with pytest.raises(ValueError):
        Scope.model_validate({**plan, **changes})


def test_custom_plan_has_no_implicit_authority():
    """A signed relation cannot select a remote model, new tools or unsupported scopes."""
    from app.services.synergy_provider import Scope
    from tests.fixtures.synergy_configured import profile

    plan = {
        "workspace": "w",
        "app": "a",
        "owner": "o",
        "actor": "agent",
        "actor_revision": "1",
        "artifact": "signed",
        "definition": "v1",
        "needs": "n",
        "offers": "r",
        "need_type": "nt",
        "offer_type": "rt",
        "objective": "obj",
        "objective_revision": "1",
        "anchor": "first",
        "chat_thread": "thread",
        "chat_title": "Private",
        "expires": time.time() + 100,
        "linked_requests": True,
        "purpose": "archives.v1",
        "relation": profile("archives.v1"),
    }
    assert Scope.model_validate(plan).private_operations == []
    for change in [
        {"linked_requests": False},
        {"purpose": "resources.v1"},
        {"public_alias_review": "deepseek-v4.1-flash", "aliases": {"a": "b"}},
        {"aliases": {"a": "b"}},
        {"private_operations": ["reserve"]},
    ]:
        with pytest.raises(ValueError):
            Scope.model_validate({**plan, **change})


@pytest.mark.parametrize(
    "field,value",
    [
        ("review", "2000-01-01"),
        ("review", "later"),
        ("stage", "Paused"),
        ("stage", "Draft"),
        ("stage", "Retired"),
        ("steward", " "),
        ("beneficiaries", ""),
        ("baseline", ""),
        ("target", "a" * 181),
        ("focus", "two\nlines"),
    ],
)
def test_goal_eligibility_and_minimum_disclosure(field, value):
    """Only ready, measurable, current goals may supplement a purpose."""
    from datetime import datetime, timezone

    from app.services.synergy_goals import describe

    goal = SimpleNamespace(
        custom_fields={
            "review": datetime.now(timezone.utc).date().isoformat(),
            "stage": "Ready",
            "steward": "Private name",
            "beneficiaries": "Private team",
            "baseline": "Private measurement",
            "target": "Five completed projects",
        },
        status="active",
        visibility="inherit",
        id="n.Entry.goal",
        track_id="n.Track.goals",
        title="More hands-on experience",
        updated_at="2026-12-01T00:00:00Z",
        record_revision=2,
    )
    choice = describe(goal)
    assert set(choice) == {"id", "title", "target", "focus", "version", "path"}
    assert choice["focus"] == "" and "Private" not in str(choice)
    goal.custom_fields[field] = value
    assert describe(goal) is None
