"""Signed App defaults for administrator-reviewed workspace profiles."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

TemplateKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
PackageSlug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,79}$")]
CapabilityKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
CapabilityKeys = Annotated[list[CapabilityKey], Field(min_length=1, max_length=100)]


class AppProfileTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    key: TemplateKey
    revision: int = Field(ge=1)
    audience: Literal["public", "staff"]
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]
    description: str = Field(default="", max_length=120)
    persona: str = Field(default="", max_length=3000)
    icon: Literal["integral", "book", "search", "message"] = "integral"
    requested_capabilities: dict[PackageSlug, CapabilityKeys] = Field(
        default_factory=dict, max_length=32
    )

    @field_validator("requested_capabilities")
    @classmethod
    def distinct_capabilities(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        if any(len(keys) != len(set(keys)) for keys in value.values()):
            raise ValueError("Repeated requested capability")
        return {package: sorted(keys) for package, keys in value.items()}


def parse_templates(raw: object) -> list[dict]:
    """Validate and normalize an App's bounded list of workspace profile defaults."""
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError("Expected an array of at most 16 profile templates")
    templates = [AppProfileTemplate.model_validate(item) for item in raw]
    if len({item.key for item in templates}) != len(templates):
        raise ValueError("Repeated profile template key")
    return [item.model_dump() for item in templates]
