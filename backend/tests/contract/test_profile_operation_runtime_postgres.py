"""One shared executor for distinct installed App effects and approval modes."""

import pytest

from app.agentive.services import profile_management
from app.config import settings
from app.models.nodes import Entry
from app.services.profile_operation_runtime import (
    ProfileInvocation,
    invoke_profile_operation,
)
from tests.contract.test_profile_grants_postgres import FLAGS, ROOT, URL, _ok, _setup

pytestmark = [pytest.mark.contract, pytest.mark.postgres, pytest.mark.asyncio]


@pytest.mark.parametrize("kind", ["read", "execute"])
@pytest.mark.parametrize("mode", ["off", "standing", "review"])
@pytest.mark.parametrize(
    "type_key,field,value",
    [("reservation", "seats", 3), ("inspection", "passed", True)],
)
async def test_profile_operation_modes(
    authenticated_client,
    test_user,
    tmp_path,
    monkeypatch,
    mode,
    type_key,
    field,
    value,
    kind,
):
    profile = "staff" if type_key == "inspection" else "public"
    audience = "internal" if profile == "staff" else "public"
    schema = dict(
        type="object",
        additionalProperties=False,
        properties={
            "track_id": {"type": "string"},
            "value": {"type": "boolean" if isinstance(value, bool) else "integer"},
        },
        required=["track_id", "value"],
    )
    output = dict(
        type="object",
        additionalProperties=False,
        properties={"saved": {"type": "boolean"}},
        required=["saved"],
    )
    extra = dict(
        tracks=[
            dict(
                key="records",
                name="Records",
                description="Independently typed records for the profile execution contract test.",
                entry_types=[
                    dict(
                        key=type_key,
                        name=type_key,
                        fields=[
                            dict(
                                key=field,
                                name=field,
                                type="boolean" if isinstance(value, bool) else "number",
                            )
                        ],
                    )
                ],
                views=[
                    dict(
                        key="records",
                        name="Records",
                        view_type="feed",
                        entry_type_keys=[type_key],
                        default_entry_type=type_key,
                    )
                ],
            )
        ],
        tools=[
            dict(
                key="save",
                name="Save record",
                handler_ref="tools.records:save",
                parameters_schema=schema,
            )
        ],
        operations=[
            dict(
                key="save",
                name="Save record",
                tool="save",
                kind=kind,
                agent_invocation="direct",
                idempotency_key="required",
                policy_action="entry.create",
                input_schema=schema,
                output_schema=output,
                authorization=dict(
                    roles=["editor"],
                    targets=[dict(input="track_id", kind="track")],
                    mutations=[
                        dict(
                            kind="create",
                            entry_type=type_key,
                            fields=[field],
                            top_level=["title", "body"],
                        )
                    ],
                ),
            )
        ],
    )
    exports = dict(
        version=1,
        operations=[
            dict(key="save", tool="save", audience=audience, tool_audience=audience)
        ],
        skills=[],
    )
    code = f"""async def save(payload, ctx):
    row = await ctx.create_entry(track_id=payload["track_id"], entry_type_key={type_key!r}, title="Synthetic record", custom_fields={{{field!r}: payload["value"]}})
    if row is None:
        raise ValueError("Write denied")
    return {{"saved": True}}
"""
    if kind == "read":
        extra["operations"][0]["timeout_seconds"] = 30
        code = 'async def save(payload, ctx):\n    await ctx.get_app_settings(ctx.bundle_slug)\n    return {"saved": True}\n'
        extra["operations"][0]["authorization"]["mutations"] = []
    ws, h, app, r = await _setup(
        authenticated_client,
        test_user,
        tmp_path,
        monkeypatch,
        slug=f"{type_key}-{kind}-{mode}",
        exports=exports,
        extra=extra,
        files={"tools/records.py": code},
    )
    if profile == "staff":
        published = _ok(
            await authenticated_client.post(
                ROOT + "/publish",
                headers=h,
                json=dict(
                    key=profile,
                    expected_revision=r,
                    offer_in_workspace_chat=True,
                ),
            )
        )
        r = published["revision"]
    from app.services.access_delegation import create_binding

    await create_binding(
        actor_id=test_user.id,
        app_id=app,
        subject_kind="human",
        subject_id=test_user.id,
        role="editor",
        conditions=[],
    )
    for flag in FLAGS:
        monkeypatch.setattr(settings, flag, [ws])
    page = _ok(
        await authenticated_client.post(
            ROOT + "/capability-settings",
            headers=h,
            json=dict(key=profile, app_id=app, expected_revision=r),
        )
    )
    modes = {
        row["key"]: mode if row["key"] == "save" else "off"
        for row in page["candidates"]
    }
    saved = _ok(
        await authenticated_client.put(
            URL,
            headers=h,
            json=dict(
                key=profile,
                request_id="test-save-profile",
                expected_revision=r,
                changes=[
                    dict(
                        app_id=app,
                        source_fingerprint=page["source_fingerprint"],
                        modes=modes,
                        within_skill={},
                    )
                ],
            ),
        )
    )
    from app.models.edges import CONTAINS
    from app.models.nodes import App

    tracks = await (await App.get(app)).nodes(
        edge=[CONTAINS], node=["Track"], direction="out", limit=10
    )
    track = next(t for t in tracks if t.template_id == "records")
    config = await profile_management.record(ws)
    invocation = ProfileInvocation(
        ws,
        profile,
        config.profiles[profile]["published"]["version"],
        app,
        "save",
        event_id="synthetic-one",
    )

    async def admitted():
        return True

    from app.api.errors import InsufficientPermissionsError

    # Knowing the profile ID never confers invocation authority.
    from app.exceptions import AuthorizationUnavailableError
    from app.schemas.policy import Subject
    from app.services.app_operations.dispatch import invoke_app_operation

    with pytest.raises(
        InsufficientPermissionsError, match="Named profile App operation unavailable"
    ):
        await invoke_app_operation(
            user_id=test_user.id,
            subject=Subject(
                kind="agent", id=config.profiles[profile]["service_principal_id"]
            ),
            workspace_id=ws,
            app_id=app,
            operation_key="save",
            payload={"track_id": track.id, "value": value},
            idempotency_key="unbound-call",
        )
    if mode == "off":
        with pytest.raises(InsufficientPermissionsError):
            await invoke_profile_operation(
                invocation, {"track_id": track.id, "value": value}, admitted
            )
        assert not await Entry.find({"track_id": track.id})
        return
    if profile == "staff":
        from app.agentive.harness.connection_profile import (
            build_connection_profile_tools,
        )

        binding, _ = await profile_management.open_published_profile_with_identity(
            ws,
            "native-chat",
            test_user.id,
            native_profile_key=profile,
        )
        tools = build_connection_profile_tools(
            binding, binding.declarations, event_id=invocation.event_id
        )
        assert len(tools) == 1
        result = await tools[0].function(None, track_id=track.id, value=value)
    else:
        result = await invoke_profile_operation(
            invocation, {"track_id": track.id, "value": value}, admitted
        )
    if mode == "review":
        assert result["output"]["status"] == "pending"
        assert not await Entry.find({"track_id": track.id})
        from app.services.approval_executor import execute_approval

        result = await execute_approval(
            approval_id=result["output"]["approval_id"], approver_user_id=test_user.id
        )

    async def revoked():
        return False

    with pytest.raises(InsufficientPermissionsError):
        await invoke_profile_operation(
            invocation, {"track_id": track.id, "value": value}, revoked
        )
    if mode == "review":
        from dataclasses import replace

        pending = await invoke_profile_operation(
            replace(invocation, event_id="synthetic-two"),
            {"track_id": track.id, "value": value},
            admitted,
        )
        _ok(
            await authenticated_client.put(
                URL,
                headers=h,
                json=dict(
                    key=profile,
                    request_id="withdraw-profile",
                    expected_revision=saved["revision"],
                    withdraw=[app],
                    changes=[],
                ),
            )
        )
        with pytest.raises(
            (InsufficientPermissionsError, AuthorizationUnavailableError)
        ):
            await execute_approval(
                approval_id=pending["output"]["approval_id"],
                approver_user_id=test_user.id,
            )
    rows = await Entry.find({"track_id": track.id})
    if kind == "read":
        assert rows == []
        return
    assert len(rows) == 1
    assert rows[0].custom_fields[field] == value
    assert rows[0].author_id == config.profiles[profile]["service_principal_id"]
    if mode == "standing":
        await invoke_profile_operation(
            invocation, {"track_id": track.id, "value": value}, admitted
        )
        assert len(await Entry.find({"track_id": track.id})) == 1
        from app.api.errors import OperationIdempotencyConflictError

        changed = False if isinstance(value, bool) else value + 1
        with pytest.raises(OperationIdempotencyConflictError):
            await invoke_profile_operation(
                invocation, {"track_id": track.id, "value": changed}, admitted
            )
        assert len(await Entry.find({"track_id": track.id})) == 1
