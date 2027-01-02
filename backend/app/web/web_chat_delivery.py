"""Authenticated sharing for installations with a separate visitor process."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import FastAPI

from app.agentive.connectors.external_chat import (
    ExternalChatAssignment,
    ExternalChatProvision,
)
from app.agentive.services.web_chat_package import SLUG
from app.connectors.channel_packages import ChannelPackageRegistry
from app.connectors.channel_runtime import _stage
from app.connectors.channel_share_check import (
    SHARE_READ_PATH,
    ApprovedEmbedDescriptor,
    bind_client_origin,
)
from app.schemas.agentive.managed_channels import ManageChannelShareQuery
from app.web.full_page_chat_composition import ResolvedWebChatRoute
from app.web.web_chat_embed_policy import (
    ManagedWebChatEmbedPolicy,
    is_canonical_embed_origin,
)
from app.web.web_chat_embed_share import (
    IssuedWebChatEmbedShare,
    create_managed_web_chat_embed_share_router,
)
from app.web.web_chat_share import (
    IssuedFullPageShare,
    create_managed_web_chat_share_router,
)


@dataclass(frozen=True)
class WebChatDelivery:
    """Fresh attestation from the serving host. Never construct from client input.

    The read port must recheck active publication, service identity, issued route
    and each transport's readiness on every read. Omit unavailable transports.
    A worker serving several installations must select by exact assignment.
    """

    route: ResolvedWebChatRoute
    embeds: tuple[ManagedWebChatEmbedPolicy, ...] = ()
    client_origin: str | None = None


@dataclass(frozen=True)
class FullPageLookup:
    """Resolve an issued route key in the full-page namespace."""

    route_key: str


@dataclass(frozen=True)
class EmbedLookup:
    """Resolve an issued reference in the embed namespace."""

    embed_reference: str


DeliveryLookup = ExternalChatAssignment | FullPageLookup | EmbedLookup


def mount_web_chat_delivery(
    staff_app: FastAPI,
    registry: ChannelPackageRegistry,
    read_current: Callable[[DeliveryLookup], Awaitable[WebChatDelivery | None]],
) -> None:
    """Attach the two authenticated GETs for a separate visitor host.

    Call once during trusted bootstrap, after catalogue admission. No visitor
    routes, grants, provisioning, credentials or publication changes.
    """
    if not registry.resolve(SLUG) or not callable(read_current):
        raise ValueError("Web Chat and a trusted delivery reader are required")
    if staff_app.middleware_stack is not None:
        raise ValueError("Mount sharing before serving requests")

    async def current(lookup: DeliveryLookup) -> WebChatDelivery | None:
        result = await read_current(lookup)
        if not isinstance(result, WebChatDelivery):
            return None
        route = result.route
        if (
            not isinstance(route, ResolvedWebChatRoute)
            or route.provision.connector_kind != SLUG
            or not route.publication
            or not is_canonical_embed_origin(route.origin)
        ):
            return None
        return result

    async def exact(
        provision: ExternalChatProvision, epoch: str, publication: tuple[str, int]
    ) -> WebChatDelivery | None:
        assignment = ExternalChatAssignment(
            provision, publication[0], str(publication[1]), epoch
        )
        delivery = await current(assignment)
        if delivery:
            r = delivery.route
            if (r.provision, r.route_epoch, r.publication) == (
                provision,
                epoch,
                publication,
            ):
                return delivery
        return None

    async def issued(
        provision: ExternalChatProvision, epoch: str, publication: tuple[str, int]
    ) -> IssuedFullPageShare | None:
        delivery = await exact(provision, epoch, publication)
        if delivery:
            route = delivery.route
            return IssuedFullPageShare(
                route.route_key, f"{route.origin}/chat/{route.route_key}"
            )
        return None

    async def resolve(key: str) -> ResolvedWebChatRoute | None:
        delivery = await current(FullPageLookup(key))
        return delivery.route if delivery and delivery.route.route_key == key else None

    def policies(
        delivery: WebChatDelivery | None,
    ) -> tuple[ManagedWebChatEmbedPolicy, ...]:
        if not delivery:
            return ()
        route = delivery.route
        return tuple(
            p
            for p in delivery.embeds
            if p.valid()
            and p.provision == route.provision
            and p.route_epoch == route.route_epoch
            and (p.profile_key, p.published_version) == route.publication
            and p.embed_origin not in (route.origin, delivery.client_origin)
        )

    async def descriptors(
        provision: ExternalChatProvision, epoch: str, publication: tuple[str, int]
    ) -> tuple[ApprovedEmbedDescriptor, ...]:
        return tuple(
            ApprovedEmbedDescriptor(p.parent_origin, p.policy_revision)
            for p in policies(await exact(provision, epoch, publication))
        )

    async def embed(
        provision: ExternalChatProvision,
        epoch: str,
        publication: tuple[str, int],
        revision: int,
        parent: str,
    ) -> IssuedWebChatEmbedShare | None:
        for p in policies(await exact(provision, epoch, publication)):
            if (p.policy_revision, p.parent_origin) == (revision, parent):
                return IssuedWebChatEmbedShare(
                    p, f"{p.embed_origin}/embed/{p.embed_reference}"
                )
        return None

    async def active(reference: str) -> ManagedWebChatEmbedPolicy | None:
        matches = [
            p
            for p in policies(await current(EmbedLookup(reference)))
            if p.embed_reference == reference
        ]
        return matches[0] if len(matches) == 1 else None

    async def client(slug: str, query: ManageChannelShareQuery) -> str | None:
        if slug != SLUG:
            return None
        delivery = await exact(
            ExternalChatProvision(query.workspace_id, slug, query.provision_id),
            query.route_epoch,
            (query.profile_key, query.published_version),
        )
        if (
            delivery
            and delivery.client_origin
            and is_canonical_embed_origin(delivery.client_origin)
        ):
            if delivery.client_origin != delivery.route.origin and all(
                p.embed_origin != delivery.client_origin for p in delivery.embeds
            ):
                return delivery.client_origin
        return None

    full = create_managed_web_chat_share_router(
        read_issued=issued, resolve_active_route=resolve
    )
    for route in full.routes:
        if route.path == SHARE_READ_PATH:
            bind_client_origin(route.endpoint, client)
    embedded = create_managed_web_chat_embed_share_router(
        read_issued=embed, read_current=active, read_approved_descriptors=descriptors
    )
    # JVSpatial precomputes its schema in get_app(). These private readers
    # must never change it or add public routes.
    if any(
        r.include_in_schema
        or r.methods != {"GET"}
        or getattr(r.endpoint, "_jvspatial_endpoint_config", {}).get("auth_required")
        is not True
        for group in (full, embedded)
        for r in group.routes
    ):
        raise ValueError("Only private sharing reads can be mounted")
    staff_app.router.routes = _stage(staff_app, (full, embedded)).routes
