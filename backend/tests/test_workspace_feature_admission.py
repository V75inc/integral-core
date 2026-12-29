"""Installer admission contract. No workspace grant, process or external send."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app import exceptions
from app.api.errors import EntitlementRequiredError
from app.services import workspace_feature_admission as admission
from app.services.operational_model_runtime import compile_canonical_manifest

KEY = "context-observer"
PACKAGE = "reviewed-operations"
REVIEWED = frozenset({admission.ReviewedProvider(PACKAGE, KEY)})
MANIFEST = {
    "operational_model_schema_version": 2,
    "scope": "app",
    "package": {"slug": PACKAGE, "name": "Reviewed operations"},
    "app": {"workspace_features": [{"provider_key": KEY, "version": 1}], "tracks": []},
}


@pytest.fixture
def installation(monkeypatch):
    app_fields = {
        "workspace_id": "workspace-a",
        "lifecycle_state": "active",
        "visibility": "private",
        "active_definition_id": "definition-a",
        "installed_from_library_id": "library-a",
        "installed_package_slug": PACKAGE,
        "installed_artifact_fingerprint": "signed-artifact-a",
        "settings": {"enabled": True, "execute": True, "grant": "owner"},
    }
    app_row = {"id": "app-a", "context": app_fields}
    definition = {
        "id": "definition-a",
        "context": {
            "workspace_id": "workspace-a",
            "app_id": "app-a",
            "status": "active",
            "manifest_fingerprint": "manifest-a",
            "canonical_manifest": deepcopy(MANIFEST),
        },
    }
    node = SimpleNamespace(id="app-a", **app_fields)
    library = SimpleNamespace(
        id="library-a",
        metadata={
            "seed_status": "active",
            "signature_verified": True,
            "signature_reason": "valid",
            "bundle_fingerprint": "signed-artifact-a",
            "slug": PACKAGE,
        },
        manifest=deepcopy(MANIFEST),
    )
    monkeypatch.setattr(
        admission, "current_definition", AsyncMock(return_value=(app_row, definition))
    )
    monkeypatch.setattr(
        admission, "App", SimpleNamespace(get=AsyncMock(return_value=node))
    )
    monkeypatch.setattr(
        admission, "platform_seed_model", AsyncMock(return_value=library)
    )
    monkeypatch.setattr(admission, "require_installed_app_entitlement", AsyncMock())
    monkeypatch.setattr(admission, "assert_library_artifact_trusted", Mock())
    monkeypatch.setattr(
        admission, "_has_current_local_signature", Mock(return_value=True)
    )
    return app_fields, definition, node, library


@pytest.mark.asyncio
async def test_approved_installed_identity_is_only_inert_setup(installation):
    result = await admission.resolve_provider("workspace-a", "app-a", KEY, REVIEWED)
    assert result == admission.ProviderAdmission(
        "workspace-a",
        "app-a",
        "definition-a",
        "manifest-a",
        "library-a",
        "signed-artifact-a",
        admission.ReviewedProvider(PACKAGE, KEY),
    )
    assert not hasattr(result, "settings")
    assert not hasattr(result, "execute")
    assert await admission.provider_is_current(result, REVIEWED)
    admission.require_installed_app_entitlement.assert_awaited()
    admission.assert_library_artifact_trusted.assert_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        "workspace",
        "wrong_app",
        "inactive",
        "public",
        "cross_definition",
        "wrong_package",
        "unsigned",
        "retired",
        "fingerprint",
        "changed_manifest",
        "authority_unavailable",
        "entitlement",
        "bundle_changed",
        "no_provider",
        "no_artifact",
    ],
)
async def test_authority_mismatch_fails_closed(failure, installation):
    fields, definition, node, library = installation
    reviewed = REVIEWED
    if failure == "workspace":
        fields["workspace_id"] = "workspace-b"
    elif failure == "wrong_app":
        node.id = "app-b"
    elif failure == "inactive":
        fields["lifecycle_state"] = "installing"
    elif failure == "public":
        fields["visibility"] = "public"
    elif failure == "cross_definition":
        definition["context"]["workspace_id"] = "workspace-b"
    elif failure == "wrong_package":
        library.metadata["slug"] = "another-package"
    elif failure == "unsigned":
        library.metadata.pop("signature_verified")
    elif failure == "retired":
        library.metadata["seed_status"] = "retired"
    elif failure == "fingerprint":
        library.metadata["bundle_fingerprint"] = "a-new-artifact"
    elif failure == "changed_manifest":
        library.manifest["app"]["workspace_features"] = []
    elif failure == "authority_unavailable":
        admission.current_definition.side_effect = (
            exceptions.AuthorizationUnavailableError()
        )
    elif failure == "entitlement":
        admission.require_installed_app_entitlement.side_effect = (
            EntitlementRequiredError()
        )
    elif failure == "bundle_changed":
        admission.assert_library_artifact_trusted.side_effect = (
            exceptions.PackageArtifactTrustError(
                message="Package artifact changed after catalog validation."
            )
        )
    elif failure == "no_provider":
        reviewed = frozenset(
            {admission.ReviewedProvider(PACKAGE, "different-provider")}
        )
    elif failure == "no_artifact":
        admission.platform_seed_model.return_value = None
    assert (
        await admission.resolve_provider("workspace-a", "app-a", KEY, reviewed) is None
    )


@pytest.mark.asyncio
async def test_new_definition_cannot_reactivate_prior_admission(installation):
    fields, definition, node, _ = installation
    old = await admission.resolve_provider("workspace-a", "app-a", KEY, REVIEWED)
    fields["active_definition_id"] = "definition-b"
    definition["id"] = "definition-b"
    definition["context"]["manifest_fingerprint"] = "manifest-b"
    node.active_definition_id = "definition-b"
    assert await admission.resolve_provider("workspace-a", "app-a", KEY, REVIEWED)
    assert not await admission.provider_is_current(old, REVIEWED)


def test_compiler_keeps_only_inert_provider_key_and_version():
    compiled = compile_canonical_manifest(manifest=deepcopy(MANIFEST), scope_hint="app")
    assert compiled["app"]["workspace_features"] == [
        {"provider_key": KEY, "version": 1}
    ]
    assert not compiled["app"]["tools"] and not compiled["app"]["hooks"]
    no_claim = deepcopy(MANIFEST)
    no_claim["app"]["workspace_features"] = []
    compiled = compile_canonical_manifest(manifest=no_claim, scope_hint="app")
    assert "workspace_features" not in compiled["app"]


@pytest.mark.parametrize(
    "declaration",
    [
        {"provider_key": "some.module:handler"},
        {"provider_key": KEY, "execute": True},
        {"provider_key": KEY, "grant": "owner"},
        {"provider_key": KEY, "version": 2},
        {"provider_key": KEY, "version": True},
    ],
)
def test_compiler_rejects_code_and_authority_in_declarations(declaration):
    manifest = deepcopy(MANIFEST)
    manifest["app"]["workspace_features"] = [declaration]
    with pytest.raises(
        exceptions.OperationalModelValidationError, match="workspace_features"
    ):
        compile_canonical_manifest(manifest=manifest, scope_hint="app")


def test_compiler_rejects_duplicate_feature_declarations():
    manifest = deepcopy(MANIFEST)
    manifest["app"]["workspace_features"] *= 2
    with pytest.raises(
        exceptions.OperationalModelValidationError, match="workspace_features"
    ):
        compile_canonical_manifest(manifest=manifest, scope_hint="app")
