"""Literal App-authored informational reads, distinct from executable operations.

Only the private authenticated preview currently consumes this declaration.
There is no generic operation registration, template interpolation or runtime
record lookup; arbitrary handler/skill/target declarations remain unsupported.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StaticAppRead(BaseModel):
    """One bounded literal content projection from a named App package."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    key: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    kind: Literal["read"] = "read"
    audience: Literal["internal", "public", "hybrid"] = "internal"
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=240)
    text: str = Field(min_length=1, max_length=1200)

    @field_validator("name", "description", "text")
    @classmethod
    def literal_text(cls, value: str) -> str:
        """Accept plain bounded text, not executable or interpolated content."""
        if (
            value.strip() != value
            or any(char in value for char in ("<", ">", "{", "}", "\x00"))
            or any(ord(char) < 32 and char not in ("\n", "\t") for char in value)
        ):
            raise ValueError("Static App read requires plain literal text")
        return value

    def tool_declaration(self) -> dict:
        """Render only the safe no-input schema; the reviewed text is output."""
        return {
            "kind": "read",
            "audience": self.audience,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        }


def parse_static_app_reads(raw: Any) -> tuple[StaticAppRead, ...]:
    """Normalize a finite App-only collection; omission means no capability."""
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError("app.static_reads must be a bounded list")
    reads = tuple(StaticAppRead.model_validate(item) for item in raw)
    if len({item.key for item in reads}) != len(reads):
        raise ValueError("Duplicate static App read key")
    return reads
