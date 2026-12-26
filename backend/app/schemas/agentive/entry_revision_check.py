"""Typed input for an opt-in Core Entry revision check."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class EntryBaseline(BaseModel):
    """Opaque Entry identity and its explicitly supplied revision."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    entry_id: Annotated[
        str, StringConstraints(pattern=r"^n\.Entry\.[A-Za-z0-9_-]+$", max_length=128)
    ]
    record_revision: Annotated[int, Field(ge=1)]


class AssessmentInput(BaseModel):
    """Pinned package and Entry inputs; no executable fields."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    artifact: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    entries: Annotated[list[EntryBaseline], Field(min_length=1, max_length=25)]
