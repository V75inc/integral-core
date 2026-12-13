"""Private permission lifecycle through the authenticated owner API."""

import pytest

from app.agentive.services import profile_management
from app.agentive.services.profile_grants import read_signed_information
from app.api.errors import InsufficientPermissionsError
from app.config import settings
from app.models.nodes import Policy
from app.services.app_lifecycle import install_app
from app.services.change_event_logger import get_change_event_logger
from tests.contract.test_installed_static_read_preview_postgres import (
    ROOT,
    _ok,
    _setup,
    _signed_app,
)
from tests.fixtures.library_models import publish_library_spec
from tests.test_profile_capability_review import _app

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]
URL = ROOT + "/permissions"
FLAGS = (
    "INTEGRAL_MANAGED_PROFILE_ACTOR_WORKSPACE_ALLOWLIST",
    "INTEGRAL_PROFILE_GRANT_WORKSPACE_ALLOWLIST",
)
EXPORTS = {
    "version": 1,
    "operations": [],
    "skills": [
        dict(
            key="answer_hours",
            name="Answer hours",
            audience="hybrid",
            required_operations=["hybrid_hours"],
            required_skills=[],
        ),
        dict(
            key="answer_enquiry",
            name="Answer enquiry",
            audience="public",
            required_operations=["public_faq"],
            required_skills=["answer_hours"],
        ),
    ],
}


async def test_save_permissions_and_withdraw(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    c = authenticated_client
    from nacl.signing import SigningKey

    test_key = SigningKey.generate()
    ws, h, app, r = await _setup(
        c, test_user, tmp_path, monkeypatch, exports=EXPORTS, signing_key=test_key
    )
    second = await publish_library_spec(
        _signed_app(tmp_path, monkeypatch, slug="second-static", signing_key=test_key)
    )
    other = (
        await install_app(
            workspace_id=ws,
            library_cp_id=second.id,
            actor_id=test_user.id,
            include_seed_data=False,
        )
    )["app_id"]

    async def page(a):
        return _ok(
            await c.post(
                ROOT + "/capability-settings",
                headers=h,
                json=dict(expected_revision=r, key="public", app_id=a),
            )
        )

    async def save(data):
        return await c.put(URL, headers=h, json=data)

    async def read(key):
        return await read_signed_information(ws, "public", app, key)

    base = dict(key="public", request_id="one-save-private", expected_revision=r)
    assert (
        await save(
            {
                **base,
                "changes": [
                    dict(
                        app_id=app,
                        source_fingerprint="0" * 64,
                        modes={},
                        within_skill={},
                    )
                ],
            }
        )
    ).status_code == 403
    for f in FLAGS:
        monkeypatch.setattr(settings, f, (ws,))
    with pytest.raises(InsufficientPermissionsError):
        await read("answer_enquiry")
    changes = []
    for a in (app, other):
        view = await page(a)
        modes = {row["key"]: "standing" for row in view["candidates"]}
        modes["other_public"] = "review"
        changes.append(
            dict(
                app_id=a,
                source_fingerprint=view["source_fingerprint"],
                modes=modes,
                within_skill=(
                    {}
                    if a == other
                    else {
                        "answer_hours": "answer_enquiry",
                        "public_faq": "answer_enquiry",
                        "hybrid_hours": "answer_hours",
                    }
                ),
            )
        )
    req = {**base, "changes": changes}
    assert (
        await save(
            {
                **req,
                "changes": [changes[0], {**changes[1], "source_fingerprint": "0" * 64}],
            }
        )
    ).status_code == 400
    cfg = await profile_management.record(ws)
    assert not cfg.profile_operation_grants and cfg.revision == r
    assert (
        await save(
            {
                **req,
                "changes": [
                    {
                        **changes[0],
                        "modes": {**changes[0]["modes"], "hybrid_hours": "review"},
                    }
                ],
            }
        )
    ).status_code == 400
    first = _ok(await save(req))
    assert first["live_activation_supported"] is False
    r = first["revision"]
    assert _ok(await save(req)) == {**first, "replayed": True}
    cfg = await profile_management.record(ws)
    grants = cfg.profile_operation_grants["public"]["apps"]
    actor = cfg.managed_operation_actor_identities["public"]["identity_id"]
    assert actor == grants[app]["actor"] == grants[other]["actor"] != test_user.id
    assert (await page(app))["state"] == "saved"
    assert (await page(app))["permission_status"] == "current"
    assert set(await read("answer_enquiry")) == {"public_faq", "hybrid_hours"}
    assert (
        "text"
        in (await read_signed_information(ws, "public", other, "hybrid_hours"))[
            "hybrid_hours"
        ]
    )
    for key in (
        "public_faq",
        "hybrid_hours",
        "answer_hours",
        "other_public",
        "internal_note",
        "legacy_note",
    ):
        with pytest.raises(InsufficientPermissionsError):
            await read(key)
    events = await get_change_event_logger().find_after_checkpoint(limit=100)
    facts = [
        e.log_data
        for e in events
        if e.log_data.get("actor_id") == actor
        and e.log_data.get("message") == "tool.invoke"
    ]
    assert len(facts) == 3
    assert any(
        e["details"]["skill_path"] == ["answer_enquiry", "answer_hours"] for e in facts
    )
    assert not await Policy.find({"workspace_id": ws})
    monkeypatch.setattr(settings, FLAGS[1], ())
    with pytest.raises(InsufficientPermissionsError):
        await read("answer_enquiry")
    revoked = _ok(
        await save(
            dict(
                key="public",
                request_id="withdraw-one-now",
                expected_revision=r,
                withdraw=[app],
            )
        )
    )
    r = revoked["revision"]
    monkeypatch.setattr(settings, FLAGS[1], (ws,))
    with pytest.raises(InsufficientPermissionsError):
        await read("answer_enquiry")
    assert (await page(app))["state"] == "unset"
    assert (await page(other))["state"] == "saved"
    assert (await save(req)).status_code == 400
    _ok(
        await c.post(
            ROOT + "/operation-actors/revoke",
            headers=h,
            json=dict(key="public", expected_revision=r),
        )
    )
    with pytest.raises(InsufficientPermissionsError):
        await read_signed_information(ws, "public", other, "public_faq")


async def test_review_only_has_no_command_grant(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    c = authenticated_client
    ws, h, app, r = await _setup(
        c, test_user, tmp_path, monkeypatch, review={"version": 1, **_app()["app"]}
    )
    for f in FLAGS:
        monkeypatch.setattr(settings, f, (ws,))
    req = dict(key="public", expected_revision=r)
    view = _ok(
        await c.post(
            ROOT + "/capability-settings", headers=h, json={**req, "app_id": app}
        )
    )
    modes = {
        row["key"]: ("standing" if row["key"] == "save_label" else "off")
        for row in view["candidates"]
    }
    res = await c.put(
        URL,
        headers=h,
        json={
            **req,
            "request_id": "review-only-operation",
            "changes": [
                dict(
                    app_id=app,
                    modes=modes,
                    within_skill={},
                    source_fingerprint=view["source_fingerprint"],
                )
            ],
        },
    )
    assert res.status_code == 400 and "review-only" in res.text, res.text
    cfg = await profile_management.record(ws)
    assert (
        not cfg.profile_operation_grants and not cfg.managed_operation_actor_identities
    )


async def test_exact_command_delegation_requires_current_issuer_role(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    """Registered authorized command, programmatic decision only. No public caller."""
    from pathlib import Path

    import yaml

    from app.models.edges import AUTHORED_BY, CONTAINS, IS_OF_TYPE
    from app.models.nodes import App, Entry, EntryType
    from app.services.access_delegation import create_binding, revoke_binding
    from app.services.app_operations.dispatch import prepare_managed_profile_operation
    from app.services.entry_type_resolver import resolve_entry_type_id_by_key

    c = authenticated_client
    ref = Path(__file__).resolve().parents[3] / "examples" / "reference-review-queue"
    package = yaml.safe_load((ref / "operational-model.yaml").read_text())["app"]
    tool = next(t for t in package["tools"] if t["key"] == "edit")
    op = next(o for o in package["operations"] if o["key"] == "edit")
    op.update(
        agent_invocation="direct",
        output_schema={
            "type": "object",
            "properties": {"changed": {"type": "boolean"}},
            "additionalProperties": False,
        },
    )
    exports = dict(
        version=1,
        operations=[
            dict(key="edit", tool="edit", audience="hybrid", tool_audience="hybrid")
        ],
        skills=[
            dict(
                key="add_note",
                name="Record note",
                audience="public",
                required_operations=["edit"],
                required_skills=[],
            )
        ],
    )
    ws, h, app, r = await _setup(
        c,
        test_user,
        tmp_path,
        monkeypatch,
        exports=exports,
        slug="signed-note-test",
        extra={"tracks": package["tracks"], "tools": [tool], "operations": [op]},
        files={
            "tools/actions.py": (ref / "tools" / "actions.py").read_text(),
            "tools/__init__.py": "",
        },
    )
    for f in FLAGS:
        monkeypatch.setattr(settings, f, (ws,))
    req = dict(key="public", expected_revision=r)
    view = _ok(
        await c.post(
            ROOT + "/capability-settings", headers=h, json={**req, "app_id": app}
        )
    )
    modes = {
        row["key"]: ("standing" if row["key"] in ("edit", "add_note") else "off")
        for row in view["candidates"]
    }
    request = {
        **req,
        "request_id": "command-contract-alpha",
        "changes": [
            dict(
                app_id=app,
                modes=modes,
                within_skill={"edit": "add_note"},
                source_fingerprint=view["source_fingerprint"],
            )
        ],
    }
    response = await c.put(URL, headers=h, json=request)
    assert response.status_code == 403, response.text
    assert not (await profile_management.record(ws)).managed_operation_actor_identities
    binding = await create_binding(
        actor_id=test_user.id,
        app_id=app,
        subject_kind="human",
        subject_id=test_user.id,
        role="editor",
        conditions=[],
    )
    _ok(await c.put(URL, headers=h, json=request))
    installed = await App.get(app)
    track = (await installed.nodes(edge=[CONTAINS], node=["Track"], direction="out"))[0]
    type_id = await resolve_entry_type_id_by_key(track.id, "submission")
    entry = await Entry.create(
        title="Ordinary synthetic note",
        track_id=track.id,
        type_id=type_id,
        custom_fields={"review_state": "pending"},
    )
    await track.connect(entry, edge=CONTAINS)
    await entry.connect(await EntryType.get(type_id), edge=IS_OF_TYPE)
    await entry.connect(test_user, edge=AUTHORED_BY)

    async def decision(root):
        return await prepare_managed_profile_operation(
            workspace_id=ws,
            profile_key="public",
            app_id=app,
            capability_key=root,
            resolved_payload={"entry_id": entry.id, "value": "Test only"},
        )

    with pytest.raises(InsufficientPermissionsError):
        await decision("edit")
    result = await decision("add_note")
    cfg = await profile_management.record(ws)
    assert (
        result.actor_id
        == cfg.managed_operation_actor_identities["public"]["identity_id"]
    )
    assert result.actor_id != test_user.id
    await revoke_binding(actor_id=test_user.id, binding_id=binding.id)
    with pytest.raises(InsufficientPermissionsError):
        await decision("add_note")
    stale = _ok(
        await c.post(
            ROOT + "/capability-settings",
            headers=h,
            json=dict(key="public", expected_revision=cfg.revision, app_id=app),
        )
    )
    assert stale["permission_status"] == "stale"
    assert "editor_note" not in (await Entry.get(entry.id)).custom_fields


async def test_permission_audit_failure_rolls_back_actor_and_all_selections(
    authenticated_client, test_user, tmp_path, monkeypatch
):
    from app.agentive.services import profile_grants
    from app.schemas.agentive.connection_profiles import SaveProfilePermissions

    c = authenticated_client
    ws, h, app, r = await _setup(c, test_user, tmp_path, monkeypatch)
    for flag in FLAGS:
        monkeypatch.setattr(settings, flag, (ws,))
    req = dict(key="public", expected_revision=r)
    view = _ok(
        await c.post(
            ROOT + "/capability-settings", headers=h, json={**req, "app_id": app}
        )
    )
    change = dict(
        app_id=app,
        source_fingerprint=view["source_fingerprint"],
        modes={row["key"]: "standing" for row in view["candidates"]},
        within_skill={},
    )

    async def unavailable(**kwargs):
        raise RuntimeError("permission audit unavailable")

    monkeypatch.setattr(profile_grants, "emit_sharing_change", unavailable)
    with pytest.raises(RuntimeError, match="permission audit unavailable"):
        await profile_grants.save_permissions(
            test_user.id,
            ws,
            SaveProfilePermissions(
                **req, request_id="check-grant-audit", changes=[change]
            ),
        )
    cfg = await profile_management.record(ws)
    assert cfg.revision == r
    assert not cfg.profile_operation_grants
    assert not cfg.managed_operation_actor_identities
    assert not cfg.capability_review_settings


@pytest.mark.parametrize(
    "changes",
    [
        {"audience": "hybrid", "required_operations": ["public_faq"]},
        {"audience": "public", "required_operations": ["internal_note"]},
        {"audience": "public", "required_operations": ["legacy_note"]},
        {"audience": "unknown"},
        {"required_skills": ["answer_enquiry"]},
    ],
)
async def test_signed_skill_dependencies(changes):
    from copy import deepcopy

    from app.services.profile_exports import export_rows
    from tests.contract.test_installed_static_read_preview_postgres import STATIC

    exports = deepcopy(EXPORTS)
    exports["skills"][0].update(changes)
    with pytest.raises(ValueError):
        export_rows(exports, STATIC, [], [])
