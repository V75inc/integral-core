"""Closed review input for the Core Entry revision assessment schedule."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.agentive.entry_revision_check import AssessmentInput


class AssessmentScheduleProposal(BaseModel):
    """Exactly one bounded schedule for the internal Core assessment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    app_id: Annotated[
        str,
        StringConstraints(
            pattern=r"^n\.(?:WorkspaceApp|App)\.[A-Za-z0-9_-]+$", max_length=128
        ),
    ]
    definition_id: Annotated[
        str,
        StringConstraints(
            pattern=r"^n\.ApplicationDefinition\.[A-Za-z0-9_-]+$", max_length=128
        ),
    ]
    assessment: AssessmentInput
    first_due_at: datetime
    expires_at: datetime
    slot_ttl_seconds: Annotated[int, Field(strict=True, ge=60, le=86400)]
    cron: Annotated[str, StringConstraints(max_length=128)] = ""
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=64)] = "UTC"
