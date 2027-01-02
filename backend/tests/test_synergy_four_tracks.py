"""Offline production code paths. The graph store and model transport are controlled."""

import json
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace as Row
from unittest.mock import AsyncMock

import pytest
from nacl.encoding import Base64Encoder
from nacl.signing import SigningKey

from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.modules.synergy import Policy
from app.modules.synergy_discovery import Audit, Output, SourceDiscovery
from app.modules.synergy_records import TRACKS, schema
from app.services import (
    permissions,
    resource_location,
)
from app.services import synergy_discovery as d
from app.services import synergy_goals as goals
from app.services import (
    synergy_insights,
)
from app.services import synergy_observer as o
from app.services import synergy_provider as provider
from app.services import synergy_setup as setup
from app.services import synergy_stream as stream
from app.services import (
    workspace_features,
    workspace_insights,
)
from app.services.operational_model_signature import compute_bundle_payload


def test_minimal_forms():
    """Check all four native editors without a social workflow."""
    assert list(TRACKS) == ["goal", "strategy", "action", "evidence"]
    fields = {role: {f["key"]: f for f in schema(role)["fields"]} for role in TRACKS}
    assert {
        r: {k for k, f in row.items() if f["required"]} for r, row in fields.items()
    } == {"goal": {"stage"}, "action": set(), "strategy": set(), "evidence": {"source"}}
    assert fields["strategy"]["basis"]["relation"]["many"]
    assert fields["action"]["goal"]["relation"]["target_entry_types"] == ["Goal"]
    assert "Contradicts" in fields["evidence"]["bearing"]["enum"]
    assert "uncertainty" in fields["evidence"] and "corrects" in fields["evidence"]
    assert all(
        not (
            {"beneficiaries", "responsible", "steward", "baseline", "version"}
            & set(fields[k])
        )
        for k in fields
    )


BASE = {
    "workspace": "w",
    "app": "s",
    "definition": "v1",
    "artifact": "artifact",
    "owner": "owner",
}
SOURCE = {"app": "operations", "track": "events", "type_id": "event"}
MODEL = SourceDiscovery(mode="sources", model=d.provider.MODEL, calls=4)


def plan(**kw):
    """Build a signed-scope payload without loading any real credentials."""
    return provider.Scope.model_validate(
        {
            **BASE,
            "actor": "agent",
            "actor_revision": "1",
            "expires": time.time() + 1000,
            "purpose": "discover.v1",
            "objective": "n.Entry.goal",
            "objective_revision": "1@now",
            "chat_thread": "thread",
            "chat_title": "Scope",
            "inputs": [SOURCE],
            "discovery": MODEL,
            **kw,
        }
    )


@pytest.mark.parametrize(
    "invalid",
    [
        {"inputs": []},
        {"inputs": [SOURCE, SOURCE]},
        {"inputs": [SOURCE] * 3},
        {"inputs": [{**SOURCE, "app": ""}]},
        {"private_operations": ["flag"]},
        {"needs": "another"},
        {"discovery": None},
        {"objective_revision": ""},
    ],
)
def test_no_mixed_legacy_or_widened_grant(invalid):
    """Only distinct, typed, bounded read inputs are eligible."""
    with pytest.raises(ValueError):
        plan(**invalid)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role,fields",
    [
        ("goal", {"stage": "Ready", "focus": "Keep current capacity"}),
        ("strategy", {}),
        ("action", {}),
        (
            "evidence",
            {
                "source": "Shift log",
                "bearing": "Contradicts",
                "uncertainty": "Clock offset unknown",
            },
        ),
    ],
)
async def test_integral_native_form_validation(role, fields):
    """Exercise Core's real normalization and create validator with no database writes."""
    from app.services.operational_model_entry_fields import (
        validate_and_materialize_entry_custom_fields,
    )
    from app.services.operational_model_runtime import normalize_entry_type_form_schema

    kind = Row(
        id="kind",
        name=TRACKS[role][1],
        track_id="track",
        form_schema=normalize_entry_type_form_schema(schema(role)),
    )

    async def parse(custom, title="Compare timestamps"):
        return await validate_and_materialize_entry_custom_fields(
            track=Row(id="track"),
            entry_type=kind,
            custom_fields=custom,
            runtime_tier={},
            source_entry_title=title,
            materialize=False,
        )

    output, references = await parse(fields)
    assert not references and all(output.get(k) == v for k, v in fields.items())
    with pytest.raises(BadRequestError):
        await parse(fields, "")
    if role in ("goal", "evidence"):
        with pytest.raises(BadRequestError):
            await parse({})


@pytest.fixture
def signed_setup(tmp_path, monkeypatch):
    """Use an independent test signer, with no live credentials, bundle or workspace."""
    root = tmp_path / "s"
    root.mkdir()
    key = SigningKey.generate()
    monkeypatch.setenv("INTEGRAL_SYNERGY_SCOPE_DIR", str(tmp_path))
    monkeypatch.setenv(
        "INTEGRAL_SYNERGY_SCOPE_PUBKEY",
        key.verify_key.encode(encoder=Base64Encoder).decode(),
    )

    def write(scope, notice=None):
        (root / "scope.json").write_text(scope.model_dump_json())
        if notice:
            (root / "notice.json").write_text(json.dumps(notice))
        (root / "signature.bin").write_bytes(
            key.sign(compute_bundle_payload(root)).signature
        )
        return root

    identity = provider.ProviderAdmission(
        "w", "s", "v1", "fixture", "test", "artifact", provider.PROVIDER
    )
    return identity, write


@pytest.mark.asyncio
@pytest.mark.parametrize("n", [1, 2])
async def test_signed_input_authority(signed_setup, monkeypatch, n):
    """Factory admits the reviewed set only. Revoking the grant stops subsequent reads."""
    identity, write = signed_setup
    inputs = [SOURCE, {"app": "monitor", "track": "limits", "type_id": "limit"}][:n]
    scope = plan(inputs=inputs)
    notice = {
        "operation": "deliver_proposal_notice_v1",
        "workspace": "w",
        "app": "s",
        "slug": provider.PROVIDER.package,
        "profile": "staff",
        "principal": "agent",
        "version": "1",
        "recipient": "owner",
        "purpose": "discover.v1",
        "source_tracks": [src["track"] for src in inputs],
        "objective": scope.objective,
        "objective_revision": scope.objective_revision,
        "retain_existence": True,
        "thread": scope.chat_thread,
        "title": scope.chat_title,
        "expires": scope.expires,
    }
    root = write(scope, notice)
    assert provider.read_scope(identity)[0] == scope
    monkeypatch.setattr(
        setup.App, "get", AsyncMock(return_value=Row(owner_user_id="uid"))
    )
    monkeypatch.setattr(
        permissions, "get_user_node", AsyncMock(return_value=Row(id="uid"))
    )
    monkeypatch.setattr(stream, "inputs_current", AsyncMock(return_value=True))
    monkeypatch.setattr(o, "current_goal", AsyncMock(return_value=True))
    monkeypatch.delenv(d.SOURCE_ENV, raising=False)
    assert await provider.factory(identity) is None
    monkeypatch.setenv(d.SOURCE_ENV, json.dumps([compute_bundle_payload(root).hex()]))
    host = await provider.factory(identity)
    assert host and await host.reviewed_inputs()
    from dataclasses import replace

    g = host.template
    policy = Policy(
        purpose=g.purpose,
        enabled=True,
        needs=True,
        offers=n == 2,
        watch_sources=True,
        suggest=True,
        cloud_review=True,
        intent="Find schedule conflicts and shared risks",
    )
    reviewed = replace(
        g,
        destination="field",
        epoch="run",
        policy=policy,
        focus_goal=goals.describe(goal("Reduce failures")),
        authority_check=host._current_optional_review,
    )
    monkeypatch.setattr(o, "_grants", {})
    monkeypatch.setattr(o, "register_workspace_tools", lambda *a: None)
    monkeypatch.setattr(o, "register_workspace_hooks", lambda *a: None)
    o.install(reviewed)
    assert o._grants[g.workspace, g.slug] is reviewed
    o.revoke(reviewed)
    assert not o._grants
    assert [item[0] for item in stream.bindings(host.template)] == notice[
        "source_tracks"
    ]
    assert not host.template.write_to and not host.template.operations
    monkeypatch.delenv(d.SOURCE_ENV)
    assert not await host.reviewed_inputs()
    wrong = write(scope, {**notice, "source_tracks": ["unrelated"]})
    monkeypatch.setenv(d.SOURCE_ENV, json.dumps([compute_bundle_payload(wrong).hex()]))
    assert await provider.factory(identity) is None


@pytest.mark.asyncio
async def test_real_setup_and_replay_with_in_memory_storage(monkeypatch, signed_setup):
    """Exercise the setup operation twice and deny unrelated activation."""
    scope = provider.RecordsOnly(**BASE, mode="records-v1", expires=time.time() + 900)
    identity, write = signed_setup
    root = write(scope)
    host = await provider.factory(identity)
    assert isinstance(host, setup.Setup)
    store = {}
    created = []
    forms = []

    @asynccontextmanager
    async def lock(*args: object, **kwargs: object):
        yield

    async def persist(**attrs):
        store[attrs["id"]] = Row(**attrs)

    async def load(cls, key):
        return store.get(key)

    async def create(user, **kw):
        workspace_features.check_catalog_change(
            "w", "s", installer=kw["_catalog_installer"]
        )
        assert user == "owner" and kw["visibility"] == "private" and kw["app_id"] == "s"
        assert (kw["title"], kw["icon"]) == ("Outcomes", "target")
        created.append(kw["title"])
        return Row(id="track-" + kw["title"])

    async def kind(user, **kw):
        forms.append(kw["form_schema"])
        return Row(id="type-" + kw["name"])

    app = Row(
        id="s",
        owner_user_id="uid",
        workspace_id="w",
        visibility="private",
        lifecycle_state="active",
        installed_package_slug=provider.PROVIDER.package,
        updated_at="1",
        settings={},
        get_context=AsyncMock(
            return_value=Row(
                find_edges_between=AsyncMock(return_value=[Row(save=AsyncMock())])
            )
        ),
    )
    monkeypatch.setattr(workspace_features, "_registry", {("w", "observer"): host})
    for mod in [setup, goals]:
        monkeypatch.setattr(mod, "get_user_node", AsyncMock(return_value=Row(id="uid")))
        monkeypatch.setattr(
            mod, "can_access_workspace", AsyncMock(return_value="owner")
        )
    monkeypatch.setattr(setup.lifecycle, "setup", AsyncMock(return_value=identity))
    monkeypatch.setattr(setup, "fresh", AsyncMock(return_value=app))
    monkeypatch.setattr(goals, "membership_write_scope", lock)
    monkeypatch.setattr(goals, "fresh", load)
    monkeypatch.setattr(goals.SynergyRecords, "create", persist)
    monkeypatch.setattr(goals, "create_track_in_space", create)
    monkeypatch.setattr(goals, "create_entry_type_for_track", kind)
    monkeypatch.setattr(goals, "_default_form", AsyncMock())
    monkeypatch.setattr(goals, "available", AsyncMock(return_value=True))
    monkeypatch.setattr(
        goals, "fetch_accessible_entries_page", AsyncMock(return_value=([], {}))
    )
    monkeypatch.setattr(
        workspace_features, "can_access_workspace", AsyncMock(return_value="owner")
    )
    update = {"version": "1", "setup": "outcomes"}
    with pytest.raises(InsufficientPermissionsError):
        await host.configure("other", update)
    assert not created
    from app.modules.synergy_outcomes import outcome_schema

    for request in (update, update, {**update, "setup": "goals"}):
        state = await workspace_features.access("w", "observer", "owner", True, request)
        assert set(state["records"]["tracks"]) == {"outcome"} and not state["running"]
    assert created == ["Outcomes"]
    assert forms == [outcome_schema()]
    assert await host.project("owner") == {"enabled": False}
    with pytest.raises(InsufficientPermissionsError):
        await host.configure("owner", {"version": "1", "policy": {"enabled": True}})
    (root / "scope.json").write_text(scope.model_dump_json() + " ")
    assert provider.read_scope(identity) is None
    with pytest.raises(InsufficientPermissionsError):
        await host.configure("owner", update)
    write(scope)
    host.stop()
    with pytest.raises(InsufficientPermissionsError):
        await host.configure("owner", update)


def goal(title):
    """Create a goal without a beneficiary, metric or prewritten plan."""
    return Row(
        title=title,
        body="DO NOT DISCLOSE",
        id="n.Entry.goal",
        track_id="goals",
        type_id="goal",
        record_revision=1,
        updated_at="now",
        visibility="inherit",
        status="active",
        custom_fields={"stage": "Ready", "focus": "Only within existing capacity"},
    )


def grant(title):
    """Build a single approved context source and no operation grant."""
    supplied = plan()
    policy = Policy(
        purpose="discover.v1",
        enabled=True,
        needs=True,
        offers=False,
        watch_sources=True,
        suggest=True,
        cloud_review=True,
        intent="Find a hidden dependency",
    )
    return o.Grant(
        workspace="w",
        app="s",
        slug=provider.PROVIDER.package,
        principal="owner",
        purpose="discover.v1",
        needs="events",
        offers="",
        need_type="event",
        offer_type="",
        write_to="",
        recipient="owner",
        epoch="run",
        expires=time.time() + 600,
        actor="agent",
        profile_version="1",
        policy=policy,
        objective="n.Entry.goal",
        objective_revision="1@now",
        focus_goal=goals.describe(goal(title)),
        inputs=tuple(supplied.inputs),
        discovery=MODEL,
        authority_check=AsyncMock(return_value=True),
        notice=Row(digest="fixture", valid=lambda _: True),
        destination="field",
    )


@pytest.mark.asyncio
async def test_parent_workspace_type_and_both_grants(monkeypatch):
    """Verify both readers, the source type and its private parent on every check."""
    g = grant("Reduce slow releases")
    parent = Row(workspace_id="w", app_id="operations", track_id="events")
    catalog = {
        "events": Row(visibility="private", workspace_id="w"),
        "event": Row(track_id="events", is_template=False),
        "operations": Row(
            workspace_id="w", visibility="private", lifecycle_state="active"
        ),
    }
    monkeypatch.setattr(
        goals,
        "records",
        AsyncMock(return_value=Row(tracks={"goal": "goals"}, types={"goal": "goal"})),
    )
    monkeypatch.setattr(
        stream, "fresh", AsyncMock(side_effect=lambda cls, key: catalog[key])
    )
    monkeypatch.setattr(
        resource_location, "locate_resource", AsyncMock(return_value=parent)
    )
    denied = set()
    monkeypatch.setattr(
        permissions,
        "can_view_track",
        AsyncMock(side_effect=lambda u, t: u not in denied),
    )
    assert await stream.inputs_current(g)
    for member in ["agent", "owner"]:
        denied.add(member)
        assert not await stream.inputs_current(g)
        denied.clear()
    for obj, key, invalid in [
        (parent, "workspace_id", "other"),
        (parent, "app_id", "other"),
        (catalog["event"], "track_id", "other"),
        (catalog["operations"], "lifecycle_state", "disabled"),
        (catalog["events"], "visibility", "public"),
    ]:
        old = getattr(obj, key)
        setattr(obj, key, invalid)
        assert not await stream.inputs_current(g)
        setattr(obj, key, old)
    assert await stream.inputs_current(g)
    assert o.valid_inputs(g)
    assert stream.selected(g) == [("events", "event")]
    with pytest.raises(BadRequestError):
        await goals.approve(
            Row(template=g, admission=True), g.policy, {"goal": None}, None
        )


CASES = [
    (
        "Reduce shipping delays",
        "Late inbound freight",
        "Dock seven closes at noon",
        "Transit change",
        "Trucks arrive after noon",
        "Timing conflict",
        "A changed arrival may miss unloading, extending dwell time.",
    ),
    (
        "Improve service reliability",
        "Deploy failures",
        "Release retries every minute",
        "Proxy limit",
        "Connections reset every minute",
        "Retry alignment",
        "The two cadences might amplify failures during deployment.",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES, ids=["logistics", "reliability"])
async def test_context_through_projection_and_retraction(monkeypatch, case):
    """Check grounding, query, citations and invalidation in two unrelated domains."""
    title, left, one, right, two, name, why = case
    g = grant(title)
    objective = goal(title)
    assert g.focus_goal["target"] == ""
    assert "DO NOT DISCLOSE" not in goals.instruction(g)
    assert "Target:" not in goals.instruction(g)
    assert objective.title in goals.instruction(g)
    rows = {
        key: Row(
            id=key,
            title=label,
            body=body,
            track_id="events",
            type_id="event",
            status="active",
            record_revision=1,
            created_at="then",
            updated_at="now",
            author_id="person",
            provenance=Row(source="human", derived_from=[]),
            visibility="inherit",
        )
        for key, label, body in [
            ("n.Entry.one", left, one),
            ("n.Entry.two", right, two),
        ]
    }
    ids = list(rows)
    blocked = set()

    async def page(gr, uid, track, kind, *, ids=None, **kw):
        return [rows[i] for i in ids if (uid, i) not in blocked], {}

    monkeypatch.setattr(stream, "page", page)
    monkeypatch.setattr(stream, "inputs_current", AsyncMock(return_value=True))
    monkeypatch.setattr(
        stream.ToolContext, "get_entry", AsyncMock(return_value=objective)
    )
    monkeypatch.setattr(goals, "resolve", AsyncMock(return_value=g.focus_goal))
    monkeypatch.setattr(d, "permitted", lambda *a: True)
    monkeypatch.setattr(o, "active", AsyncMock(return_value=g.epoch))
    data = await stream.read(g, ids)
    assert len(data) == 2 and data[0].track == data[1].track
    payload = {"request": ids[0], "offer": ids[1], "objective": g.objective}
    ctx = Row(user_id=g.actor, workspace_id=g.workspace)

    async def shared():
        proof = workspace_insights._reviewed_read.set(
            (g.actor, g.workspace, *ids, g.objective, g)
        )
        try:
            return (await workspace_insights.reviewed_shared_context(payload, ctx))[
                "common"
            ]
        finally:
            workspace_insights._reviewed_read.reset(proof)

    assert await shared()
    output = Output(
        links=[
            {
                "first": 0,
                "second": 1,
                "title": name,
                "reason": why,
                "uncertainty": "The clocks may not agree.",
                "next_decision": "Can we compare the actual timestamps?",
                "quote_first": one,
                "quote_second": two,
            }
        ]
    )
    audit = Audit(
        decisions=[
            {
                "index": 0,
                "assessment": "Compare timings",
                "countercheck": "If the clocks disagree, check timing before changing the schedule.",
                "purpose_fit": "direct",
                "support": "usable",
                "grounded": True,
            }
        ]
    )
    fake = AsyncMock(side_effect=[output, audit])
    monkeypatch.setattr(d.provider, "_complete", fake)
    state, links, verified, count, _ = await d.infer(g, data)
    assert (state, verified, count) == ("suggested", True, 2) and len(links) == 1
    assert set(fake.await_args_list[0].args[1]["entries"][0]) == {"title", "body", "id"}
    key = d.run_id(g, data)
    record = o.receipt(g, g.epoch, *data, snapshot=key)
    ref = o._identifier(o.SynergyProposal, record)
    store = {
        o.ObserverPosition: Row(
            id="pos",
            watch_ids=ids,
            watch_snapshot=key,
            discovery_status=state,
            insight_history=[],
            insight_archive=[],
        ),
        d.DiscoveryRun: Row(
            workspace="w",
            installation="s",
            epoch=g.epoch,
            actor=g.actor,
            snapshot=key,
            version=d.VERSION,
            model=d.provider.MODEL,
            route=d.provider.ROUTE,
            state=state,
            links=links,
            verified=True,
        ),
        o.SynergyProposal: Row(**record, state="suggested"),
        o.ReviewReceipt: Row(
            proposal=ref, actor=g.actor, epoch=g.epoch, reviewer=g.principal
        ),
    }
    monkeypatch.setattr(
        d, "fresh", AsyncMock(side_effect=lambda cls, key: store.get(cls))
    )
    monkeypatch.setattr(o, "runtime", AsyncMock(return_value={}))
    monkeypatch.setattr(o, "_grants", {(g.workspace, g.slug): g})
    monkeypatch.setattr(
        synergy_insights, "can_access_workspace", AsyncMock(return_value="owner")
    )
    ask = Row(
        user_id=g.principal,
        workspace_id=g.workspace,
        bundle_slug=g.slug,
        scope="tool:synergy_insights",
        job_id="",
        tool_is_write=False,
    )
    answer = await synergy_insights.read({"query": name}, ask)
    assert answer["suggestions"][0]["why"].endswith(why)
    change = answer["suggestions"][0]["would_change"]
    assert change.startswith("If the clocks disagree")
    challenge = await synergy_insights.read({"query": "clocks disagree"}, ask)
    assert challenge["suggestions"] == answer["suggestions"]
    assert all(
        k in src["path"] for k, src in zip(ids, answer["suggestions"][0]["sources"])
    )
    assert not (await synergy_insights.read({"query": "unrelated"}, ask))["suggestions"]
    assert not await d.landscape(g, "outsider")
    field = await d.landscape(g, g.principal)
    assert field["goal"]["selected"] and field["goal"]["path"] == answer["goal"]["path"]
    assert (
        field["proposal"]["nextDecision"] == answer["suggestions"][0]["next_decision"]
    )
    assert field["proposal"]["uncertainty"] == answer["suggestions"][0]["uncertainty"]
    assert field["proposal"]["countercheck"] == change

    async def unavailable():
        assert not (await d.landscape(g, g.principal)).get("proposal")
        assert not (await synergy_insights.read({"query": name}, ask))["suggestions"]
        assert (await d.infer(g, data))[0] == "stale" and fake.await_count == 2

    for eid in ids:
        for uid in (g.actor, g.principal):
            blocked.add((uid, eid))
            assert not await shared()
            await unavailable()
            blocked.clear()
        row = rows[eid]
        row.status = "deleted"
        await unavailable()
        row.status = "active"
        original = row.body
        row.record_revision = 2
        row.body = "Corrected schedule"
        await unavailable()
        row.body = original
        # Even a same-text revision is a new source requiring review.
        await unavailable()
        row.record_revision = 1
        assert (await d.landscape(g, g.principal))["proposal"]
    audit = Audit(
        decisions=[{**audit.decisions[0].model_dump(), "support": "contradicted"}]
    )
    with monkeypatch.context() as m:
        m.setattr(d.provider, "_complete", AsyncMock(side_effect=[output, audit]))
        assert (await d.infer(g, data))[:3] == ("no_match", [], True)
    objective.record_revision = 2
    assert not await shared()


def workspace_scope(**changes):
    """A configurable outcome, bound to installation rather than a fixture Goal."""
    fields = {
        "workspace_purpose": True,
        "objective": BASE["app"],
        "objective_revision": BASE["artifact"],
        "chat_thread": "",
        "chat_title": "",
        "inputs": [{"app": "s", "track": "source", "type_id": "evidence"}],
    }
    return plan(**{**fields, **changes})


@pytest.mark.parametrize(
    "change",
    [
        {"chat_thread": "internal"},
        {"chat_title": "Chat"},
        {"inbox": True},
        {"objective": "n.Entry.demo"},
        {"objective_revision": "stale"},
        {"private_operations": ["flag"]},
        {"inputs": None},
    ],
)
def test_workspace_purpose_cannot_bind_delivery_or_a_demo_goal(change):
    """The read certificate is independent of any old post or delivery grant."""
    with pytest.raises(ValueError):
        workspace_scope(**change)


@pytest.mark.asyncio
async def test_workspace_purpose_revalidates_signer_and_destination(
    signed_setup, monkeypatch
):
    """The same observation permission works for different aims, never actions."""
    from dataclasses import replace

    identity, write = signed_setup
    scope = workspace_scope()
    root = write(scope)
    monkeypatch.setattr(
        setup.App, "get", AsyncMock(return_value=Row(owner_user_id="uid"))
    )
    monkeypatch.setattr(
        permissions, "get_user_node", AsyncMock(return_value=Row(id="uid"))
    )
    monkeypatch.setattr(stream, "inputs_current", AsyncMock(return_value=True))
    monkeypatch.setattr(o, "current_goal", AsyncMock(return_value=True))
    monkeypatch.delenv(d.SOURCE_ENV, raising=False)
    assert await provider.factory(identity) is None
    monkeypatch.setenv(d.SOURCE_ENV, json.dumps([compute_bundle_payload(root).hex()]))
    host = await provider.factory(identity)
    assert host and await host.reviewed_inputs()
    g = host.template
    for aim in ("Reduce late departures", "Reduce database lock contention"):
        policy = Policy(
            purpose=g.purpose,
            enabled=True,
            needs=True,
            watch_sources=True,
            suggest=True,
            cloud_review=True,
            revisit=True,
            intent=aim,
        )
        reviewed = replace(
            g, epoch="new", policy=policy, authority_check=host._current_optional_review
        )
        assert o.valid_inputs(reviewed) and d.authorized(reviewed, policy)
        assert not reviewed.notice.valid(reviewed)
        assert not d.authorized(
            reviewed, policy.model_copy(update={"cloud_review": False})
        )
        for changes in (
            {"recipient": "other"},
            {"workspace": "elsewhere"},
            {"app": "another"},
            {"actor": "another"},
            {"destination": "native_chat"},
            {"destination": "private_inbox"},
            {"existence_allowed": True},
            {"write_to": "source"},
            {"focus_goal": {"id": "unrelated"}},
        ):
            modified = replace(reviewed, **changes)
            assert not o.valid_inputs(modified)
            assert not d.authorized(modified, policy)
        for capability in ("chat", "inbox", "execute"):
            assert not d.authorized(
                reviewed, policy.model_copy(update={capability: True})
            )

    # A correctly signed notice must not turn an existing observation into a send.
    write(scope, {"thread": "unexpected"})
    assert provider.read_scope(identity) is None
    assert not o.valid_inputs(reviewed) and not d.authorized(reviewed, policy)


@pytest.mark.asyncio
async def test_live_review_retirement_requires_current_exact_sources(monkeypatch):
    """A withdrawal is explainable without retaining an invalid recommendation."""
    from app.modules.synergy_discovery import Excerpt

    g = Row(
        workspace="w",
        app="app",
        epoch="epoch",
        actor="staff",
        principal="owner",
        notice=Row(digest="scope"),
        discovery=MODEL,
    )
    records = tuple(Excerpt(i, "r1", "t", i, "body") for i in ["new", "a", "b"])

    def receipt(entries, state, at):
        return Row(
            workspace="w",
            installation="app",
            epoch="epoch",
            actor="staff",
            version=d.VERSION,
            model=d.provider.MODEL,
            route=d.provider.ROUTE,
            snapshot=d.run_id(g, entries),
            verified=True,
            inputs=[e.id for e in entries],
            records=len(entries),
            completions=2,
            candidates=1,
            state=state,
            claimed=at,
            links=[{}] if state == "suggested" else [],
        )

    prior = receipt(records[1:], "suggested", 11)
    now = receipt(records, "no_match", 12)
    ids = [Row(run=prior.snapshot), Row(run=now.snapshot)]
    monkeypatch.setattr(d, "fresh", AsyncMock(return_value=prior))
    project = AsyncMock(
        return_value=[
            {
                "resource": "Dependency",
                "countercheck": "Check printer",
                "nextDecision": "Do not repeat",
            }
        ]
    )
    monkeypatch.setattr(d, "_project_links", project)

    async def review():
        return await d._field_review(g, now, now.snapshot, records, ids)

    result = await review()
    assert result["retired"] == {"title": "Dependency", "test": "Check printer"}
    assert result["sources"][0]["added"] and "Do not repeat" not in str(result)
    assert not await d._field_review(g, now, now.snapshot, records[1:], ids)
    project.return_value = []
    assert "retired" not in await review()
    project.reset_mock()
    prior.epoch = "other"
    assert "retired" not in await review()
    prior.epoch = "epoch"
    prior.inputs = ["hidden", "a"]
    assert "retired" not in await review()
    prior.inputs = ["b", "a"]
    assert "retired" not in await review()
    project.assert_not_awaited()
    now.verified = False
    assert await review() == {}
