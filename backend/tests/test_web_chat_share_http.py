"""Detached share reads using isolated ASGI and synthetic authorized host ports."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from app.agentive.connectors.external_chat import ExternalChatProvision
from app.api.errors import InsufficientPermissionsError
from app.web import web_chat_share
from app.web.full_page_chat_composition import ResolvedWebChatRoute
from app.web.web_chat_share import (
    IssuedFullPageShare,
    create_managed_web_chat_share_router,
)

PATH = "/api/agentive/managed-channels/public_web_chat/share"
ORIGIN = "https://visitor.example.invalid"
KEY = "test-host-opaque"
URL = f"{ORIGIN}/chat/{KEY}"
QUERY = {
    "workspace_id": "workspace",
    "provision_id": "provision",
    "route_epoch": "4",
    "profile_key": "profile",
    "published_version": "3",
}


@pytest.fixture
def ports(monkeypatch):
    """Provide independently controlled route, issued URL and manager checks."""
    app = FastAPI()

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        if request.headers.get("authorization") == "Bearer synthetic-fixture":
            request.state.user = {"id": "manager"}
        return await call_next(request)

    principal = AsyncMock(return_value=SimpleNamespace(id="manager"))
    require = AsyncMock()
    monkeypatch.setattr(web_chat_share, "get_user_node", principal)
    monkeypatch.setattr(web_chat_share, "require_profile_manager", require)
    provision = ExternalChatProvision("workspace", "public_web_chat", "provision")
    route = ResolvedWebChatRoute(provision, ORIGIN, KEY, "4", ("profile", 3))
    read = AsyncMock(return_value=IssuedFullPageShare(KEY, URL))
    resolve = AsyncMock(return_value=route)
    assert not any("share" in route.path for route in app.routes)
    app.include_router(
        create_managed_web_chat_share_router(
            read_issued=read, resolve_active_route=resolve
        )
    )
    headers = {
        "X-Integral-Scope": "ws:workspace",
        "Authorization": "Bearer synthetic-fixture",
    }
    return SimpleNamespace(
        app=app,
        route=route,
        read=read,
        resolve=resolve,
        require=require,
        headers=headers,
    )


async def _get(ports, headers=None, params=QUERY):
    async with AsyncClient(
        transport=ASGITransport(app=ports.app), base_url=ORIGIN
    ) as client:
        return await client.get(
            PATH, headers=ports.headers if headers is None else headers, params=params
        )


def _unavailable(response, status):
    assert response.status_code == status
    assert response.json() == {"kind": "unavailable"}
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio
async def test_exact_manager_reads_only_issued_share(ports):
    """Return exact DTO with repeated checks and no credentials."""
    response = await _get(ports)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        **QUERY,
        "published_version": 3,
        "kind": "approved-full-page-share-v1",
        "slug": "public_web_chat",
        "full_page_url": URL,
    }
    assert ports.require.await_count == 2
    ports.require.assert_awaited_with("manager", "workspace")
    ports.read.assert_awaited_with(ports.route.provision, "4", ("profile", 3))


@pytest.mark.asyncio
async def test_wrong_scope_and_unverified_principal_never_query_host(ports):
    """Neither workspace selection nor a caller field grants management access."""
    _unavailable(await _get(ports, headers={}), 401)
    _unavailable(await _get(ports, params={**QUERY, "workspace_id": "other"}), 400)
    _unavailable(await _get(ports, params={**QUERY, "principal_id": "manager"}), 400)
    _unavailable(await _get(ports, params=[*QUERY.items(), ("route_epoch", "4")]), 400)
    ports.require.side_effect = InsufficientPermissionsError("private error")
    _unavailable(await _get(ports), 403)
    ports.read.assert_not_awaited()
    ports.resolve.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "provision",
        "epoch",
        "publication",
        "revoked",
        "read-removed",
        "manager",
        "host-outage",
    ],
)
async def test_drift_fails_without_revealing_share(ports, change):
    """The late read rechecks reference, route identity and current role."""
    route = ports.route
    if change == "read-removed":
        ports.read.side_effect = [IssuedFullPageShare(KEY, URL), None]
    elif change == "manager":
        ports.require.side_effect = [
            None,
            InsufficientPermissionsError("private error"),
        ]
    elif change == "host-outage":
        ports.resolve.side_effect = RuntimeError("private diagnostics")
    else:
        updated = {
            "provision": replace(
                route, provision=replace(route.provision, workspace_id="other")
            ),
            "epoch": replace(route, route_epoch="5"),
            "publication": replace(route, publication=("profile", 4)),
            "revoked": None,
        }[change]
        ports.resolve.side_effect = [route, updated, updated]
    _unavailable(
        await _get(ports), {"manager": 403, "host-outage": 503}.get(change, 404)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "suffix", ["?provider=value", "#private", "/other", "/../other"]
)
async def test_only_canonical_approved_page_link_is_returned(ports, suffix):
    """Reject extra URL parts, even when returned by a trusted host port."""
    ports.read.return_value = IssuedFullPageShare(KEY, URL + suffix)
    _unavailable(await _get(ports), 404)


@pytest.mark.asyncio
async def test_split_host_reads_only_current_delivery(ports):
    """A separate staff server discovers links, never mounted visitor handlers."""
    from app.connectors.channel_packages import ChannelPackageRegistry
    from app.web.web_chat_delivery import WebChatDelivery, mount_web_chat_delivery
    from app.web.web_chat_embed_policy import ManagedWebChatEmbedPolicy
    from app.web.web_chat_management_assembly import register_web_chat_management

    staff = FastAPI(middleware=ports.app.user_middleware)
    registry = ChannelPackageRegistry()
    register_web_chat_management(registry)
    policy = ManagedWebChatEmbedPolicy(
        ports.route.provision,
        "4",
        "profile",
        3,
        1,
        "https://site.example.invalid",
        "https://frame.example.invalid",
        "issued-embed-key",
    )
    capture = WebChatDelivery(ports.route, (policy,), "https://client.example.invalid")
    read = AsyncMock(return_value=capture)
    mount_web_chat_delivery(staff, registry, read)
    readers = [r for r in staff.routes if r.path.endswith(("/share", "/embed-share"))]
    assert len(readers) == 2
    assert all(r.endpoint._jvspatial_endpoint_config["auth_required"] for r in readers)
    ports.app = staff
    with pytest.raises(ValueError, match="overlaps"):
        mount_web_chat_delivery(staff, registry, read)
    assert (await _get(ports)).json()["full_page_url"] == URL
    _unavailable(await _get(ports, headers={}), 401)
    _unavailable(await _get(ports, params={**QUERY, "route_epoch": "5"}), 404)
    async with AsyncClient(
        transport=ASGITransport(app=staff), base_url=ORIGIN, headers=ports.headers
    ) as http:
        assert (await http.get("/chat/" + KEY)).status_code == 404
        embed_path = PATH.replace("/share", "/embed-share")
        args = dict(
            **QUERY, parent_origin=policy.parent_origin, embed_policy_revision=1
        )
        assert (await http.get(embed_path, params=args)).json()[
            "embed_page_url"
        ] == policy.embed_origin + "/embed/issued-embed-key"
        read.return_value = replace(capture, embeds=())
        _unavailable(await http.get(embed_path, params=args), 404)
    read.return_value = None
    _unavailable(await _get(ports), 404)


@pytest.mark.asyncio
async def test_split_host_scopes_each_publication_and_transport(ports):
    """Serve two workspaces without a default installation or shared proof."""
    from app.agentive.connectors.external_chat import ExternalChatAssignment
    from app.connectors.channel_packages import ChannelPackageRegistry
    from app.connectors.channel_share_check import mounted_client_origin
    from app.schemas.agentive.managed_channels import ManageChannelShareQuery
    from app.web.web_chat_delivery import (
        FullPageLookup,
        WebChatDelivery,
        mount_web_chat_delivery,
    )
    from app.web.web_chat_management_assembly import register_web_chat_management

    staff = FastAPI(middleware=ports.app.user_middleware)
    registry = ChannelPackageRegistry()
    register_web_chat_management(registry)
    second = replace(
        ports.route,
        provision=ExternalChatProvision("another", "public_web_chat", "second"),
        origin="https://support.example.invalid",
        route_key="another-opaque-key",
        route_epoch="9",
        publication=("help", 12),
    )
    one = WebChatDelivery(ports.route)
    two = WebChatDelivery(second, client_origin="https://api.example.invalid")
    table = {
        ExternalChatAssignment(ports.route.provision, "profile", "3", "4"): one,
        FullPageLookup(KEY): one,
        ExternalChatAssignment(second.provision, "help", "12", "9"): two,
        FullPageLookup(second.route_key): two,
    }

    async def read(lookup):
        return table.get(lookup)

    mount_web_chat_delivery(staff, registry, read)
    ports.app = staff
    headers = {**ports.headers, "X-Integral-Scope": "ws:another"}
    params = dict(
        workspace_id="another",
        provision_id="second",
        route_epoch="9",
        profile_key="help",
        published_version=12,
    )
    response = await _get(ports, headers=headers, params=params)
    assert (
        response.json()["full_page_url"] == f"{second.origin}/chat/{second.route_key}"
    )
    ports.require.assert_awaited_with("manager", "another")
    _unavailable(await _get(ports, params=params), 400)
    request = Request({"type": "http", "app": staff})
    assert (
        await mounted_client_origin(
            request, "public_web_chat", ManageChannelShareQuery(**params)
        )
        == two.client_origin
    )
    assert (
        await mounted_client_origin(
            request,
            "public_web_chat",
            ManageChannelShareQuery(**{**QUERY, "published_version": 3}),
        )
        is None
    )
    table[FullPageLookup(second.route_key)] = one
    _unavailable(await _get(ports, headers=headers, params=params), 404)
    assert (await _get(ports)).json()["full_page_url"] == URL
