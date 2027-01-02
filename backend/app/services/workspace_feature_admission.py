"""Resolve an installed App's ability to offer inert workspace feature setup.

A resulting identity is not a grant or activation. Callers must revalidate it in
their authority boundary before issuing any reviewed setting or effect.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from jvspatial.api.exceptions import JVSpatialAPIException

from app.exceptions import AuthorizationUnavailableError
from app.models.nodes import App
from app.schemas.workspace_feature_provider import feature_declarations
from app.services.access_delegation import current_definition
from app.services.entitlements import require_installed_app_entitlement
from app.services.model_authority import platform_seed_model
from app.services.operational_model_signature import verify_bundle_signature
from app.services.package_trust import assert_library_artifact_trusted


@dataclass(frozen=True)
class ReviewedProvider:
    """Compiled host allowlist entry; never constructed from App/user input."""

    package: str
    provider: str
    version: int = 1


@dataclass(frozen=True)
class ProviderAdmission:
    """Exact installation snapshot, eligible for setup only."""

    workspace: str
    app: str
    definition: str
    manifest_fingerprint: str
    library: str
    artifact: str
    provider: ReviewedProvider


def _has_current_local_signature(metadata: dict) -> bool:
    """Optional providers need positive provenance under the currently configured signer."""
    key = os.environ.get("INTEGRAL_OPERATIONAL_MODEL_PUBKEY")
    source = metadata.get("bundle_dir_path") or metadata.get("bundle_dir")
    if not key or not isinstance(source, str) or not source:
        return False
    result = verify_bundle_signature(Path(source), key, require_signature=True)
    return result.verified is True and result.reason == "valid"


async def resolve_provider(
    workspace_id: str,
    app_id: str,
    provider_key: str,
    reviewed: frozenset[ReviewedProvider],
) -> ProviderAdmission | None:
    """Recheck rooted active App, current entitlement and positive producer trust."""
    if not workspace_id or not app_id or not provider_key or not reviewed:
        return None
    try:
        app_row, definition = await current_definition(app_id)
        app_data, def_data = app_row["context"], definition["context"]
        if (
            app_row.get("id") != app_id
            or app_data.get("workspace_id") != workspace_id
            or app_data.get("visibility") != "private"
            or app_data.get("lifecycle_state") != "active"
            or def_data.get("workspace_id") != workspace_id
            or def_data.get("app_id") != app_id
            or def_data.get("status") != "active"
            or not definition.get("id")
            or definition["id"] != app_data.get("active_definition_id")
            or not def_data.get("manifest_fingerprint")
        ):
            return None
        library_id = app_data.get("installed_from_library_id")
        package = app_data.get("installed_package_slug")
        artifact = app_data.get("installed_artifact_fingerprint")
        if not (library_id and package and artifact):
            return None
        declared = feature_declarations(def_data["canonical_manifest"])
        claim = next(
            (item for item in declared if item.provider_key == provider_key), None
        )
        if claim is None:
            return None
        provider = ReviewedProvider(package, provider_key, claim.version)
        if provider not in reviewed:
            return None
        # Entitlement takes an App node. Its current identity must agree with
        # the rooted authority row, not just a matching app name or settings.
        app = await App.get(app_id)
        if app is None or (
            app.id,
            app.workspace_id,
            app.lifecycle_state,
            app.visibility,
            app.active_definition_id,
            app.installed_from_library_id,
            app.installed_package_slug,
            app.installed_artifact_fingerprint,
        ) != (
            app_id,
            workspace_id,
            "active",
            "private",
            definition["id"],
            library_id,
            package,
            artifact,
        ):
            return None
        await require_installed_app_entitlement(app)
        library = await platform_seed_model(library_id)
        meta = library.metadata if library else {}
        if (
            library is None
            or library.id != library_id
            or meta.get("seed_status") != "active"
            or meta.get("signature_verified") is not True
            or meta.get("signature_reason") != "valid"
            or meta.get("bundle_fingerprint") != artifact
            or meta.get("slug") != package
            or feature_declarations(library.manifest) != declared
        ):
            return None
        # Keep existing generic compatibility unchanged. Here the positive
        # signature check is mandatory; the shared guard adds on-disk drift checks.
        assert_library_artifact_trusted(library)
        if not _has_current_local_signature(meta):
            return None
        return ProviderAdmission(
            workspace_id,
            app_id,
            definition["id"],
            def_data["manifest_fingerprint"],
            library_id,
            artifact,
            provider,
        )
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AuthorizationUnavailableError,
        JVSpatialAPIException,
    ):
        return None


async def provider_is_current(
    admitted: ProviderAdmission, reviewed: frozenset[ReviewedProvider]
) -> bool:
    """An old admission never follows a changed artifact, definition or claim."""
    return admitted == await resolve_provider(
        admitted.workspace, admitted.app, admitted.provider.provider, reviewed
    )
