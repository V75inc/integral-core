"""Inert declarations for reviewed workspace-feature providers."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

ProviderKey = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
]


class WorkspaceFeatureDeclaration(BaseModel):
    """A versioned identifier, never a module, grant, handler, or setting."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    provider_key: ProviderKey
    version: Literal[1] = 1

    @field_validator("version", mode="before")
    @classmethod
    def require_integer_version(cls, value) -> int:
        if type(value) is not int:
            raise ValueError("Feature provider version must be an integer")
        return value


def feature_declarations(manifest: dict) -> tuple[WorkspaceFeatureDeclaration, ...]:
    """Return bounded inert declarations without granting any authority."""
    app = manifest.get("app", {})
    if not isinstance(app, dict):
        raise ValueError("Invalid App feature declarations")
    raw = app.get("workspace_features", [])
    if not isinstance(raw, list) or len(raw) > 8:
        raise ValueError("Invalid App feature declarations")
    result = tuple(WorkspaceFeatureDeclaration.model_validate(item) for item in raw)
    if len({item.provider_key for item in result}) != len(result):
        raise ValueError("Duplicate App feature provider")
    return result
