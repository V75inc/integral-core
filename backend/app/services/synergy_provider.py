"""Host provisioning for the reviewed optional Synergy bundle.

A root-owned directory and independent scope verification key are service
configuration, not App settings. Loading a scope does not activate it.
"""

import json
import os
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.services.workspace_feature_admission import ProviderAdmission, ReviewedProvider

PROVIDER = ReviewedProvider("synergy-observer", "synergy")


class Scope(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    workspace: str
    app: str
    owner: str
    actor: str
    actor_revision: str
    artifact: str
    definition: str
    needs: str
    offers: str
    need_type: str
    offer_type: str
    objective: str
    objective_revision: str
    anchor: str
    chat_thread: str
    chat_title: str
    inbox: bool = False
    expires: float = Field(allow_inf_nan=False)


def read_scope(admission: ProviderAdmission):
    """Load the signed scope for this exact installation, when still current."""
    from app.services.operational_model_signature import verify_bundle_signature

    base = os.environ.get("INTEGRAL_SYNERGY_SCOPE_DIR")
    pubkey = os.environ.get("INTEGRAL_SYNERGY_SCOPE_PUBKEY")
    if not base or not pubkey or Path(admission.app).name != admission.app:
        return None
    try:
        root = Path(base).resolve(strict=True)
        bundle = (root / admission.app).resolve(strict=True)
        if bundle.parent != root or not bundle.is_dir():
            return None
        # The operator-signed scope bundle may contain only the declared inputs.
        # Reject links and large files before calling the shared verifier.
        files = {p.name: p for p in bundle.iterdir()}
        if set(files) != {"scope.json", "notice.json", "signature.bin"} or any(
            p.is_symlink() or not p.is_file() or p.stat().st_size > 16384
            for p in files.values()
        ):
            return None
        result = verify_bundle_signature(bundle, pubkey, require_signature=True)
        if result.verified is not True or result.reason != "valid":
            return None
        scope = Scope.model_validate(json.loads(files["scope.json"].read_text()))
        if (
            (scope.workspace, scope.app, scope.artifact, scope.definition)
            != (
                admission.workspace,
                admission.app,
                admission.artifact,
                admission.definition,
            )
            or scope.owner == scope.actor
            or scope.needs == scope.offers
            or not time.time() < scope.expires
        ):
            return None
        return scope, bundle, pubkey
    except (OSError, ValueError, TypeError):
        return None


async def factory(admission: ProviderAdmission):
    """Build the reviewed observer, but never activate it from package data."""
    from app.models.nodes import App, EntryType, Track
    from app.services import native_app_notices as notices
    from app.services import synergy_observer as observer
    from app.services.hooks.registry import ToolContext
    from app.services.operational_model_signature import compute_bundle_payload
    from app.services.permissions import can_view_track, get_user_node
    from app.services.resource_location import locate_resource
    from app.services.synergy_workspace import Workspace

    if admission.provider != PROVIDER:
        return None
    supplied = read_scope(admission)
    if supplied is None:
        return None
    scope, bundle, pubkey = supplied
    authority = notices.Authority(
        bundle,
        pubkey,
        compute_bundle_payload(bundle).hex(),
        scope.chat_thread,
        scope.chat_title,
    )
    g = observer.Grant(
        workspace=scope.workspace,
        app=scope.app,
        slug=PROVIDER.package,
        principal=scope.owner,
        purpose="operations.v1",
        needs=scope.needs,
        offers=scope.offers,
        need_type=scope.need_type,
        offer_type=scope.offer_type,
        write_to=scope.needs,
        recipient=scope.owner,
        epoch="",
        expires=scope.expires,
        actor=scope.actor,
        profile_version=scope.actor_revision,
        notice=authority,
        objective=scope.objective,
        objective_revision=scope.objective_revision,
    )

    async def reviewed_inputs():
        if read_scope(admission) != supplied or not authority.valid(g):
            return False
        app = await App.get(g.app)
        owner = await get_user_node(g.principal)
        if not app or not owner or app.owner_user_id != owner.id:
            return False
        for track_id, type_id in ((g.needs, g.need_type), (g.offers, g.offer_type)):
            track = await Track.get(track_id)
            typ = await EntryType.get(type_id)
            loc = await locate_resource("track", track_id)
            if not (
                track
                and track.visibility == "private"
                and typ
                and loc
                and loc.workspace_id == g.workspace
                and loc.app_id == g.app
                and loc.track_id == track_id
                and typ.track_id == track_id
                and not typ.is_template
                and await can_view_track(g.actor, track_id)
                and await can_view_track(g.principal, track_id)
            ):
                return False
        context = ToolContext(
            user_id=g.actor,
            workspace_id=g.workspace,
            scope="app:" + g.app,
            read_only=True,
        )
        return bool(
            await observer.read(g, context, scope.anchor, "need")
            and await observer.current_goal(g, context)
        )

    if not await reviewed_inputs():
        return None
    return Workspace(
        g,
        observer,
        scope.anchor,
        admission=admission,
        reviewed_inputs=reviewed_inputs,
        inbox_allowed=scope.inbox,
    )
