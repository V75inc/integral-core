"""Read-only projection of an authorized, explicitly declared task Entry."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.contracts.task_semantics import TaskStatus
from app.schemas.resident_assignment import AssignmentReadiness, AssignmentState


class TaskSource(BaseModel):
    """A currently authorized canonical Entry link, never cached evidence."""

    entry_id: str
    title: str
    href: str
    revision: int


class TaskDependency(BaseModel):
    source: TaskSource
    status: TaskStatus | None = None
    completion: Literal["not_claimed", "unverified", "verified"] = "not_claimed"


class TaskTrackingView(BaseModel):
    status: TaskStatus | None = None
    owner_state: Literal["unmapped", "unset", "unavailable", "linked"] = "unmapped"
    owner: TaskSource | None = None
    project_state: Literal["unmapped", "unset", "unavailable", "linked"] = "unmapped"
    project: TaskSource | None = None
    blocker: str | None = None
    dependency_state: Literal["unmapped", "none", "clear", "blocked", "unknown"] = (
        "unmapped"
    )
    dependencies: list[TaskDependency] = Field(default_factory=list)
    completion: Literal["not_claimed", "unverified", "verified"] = "not_claimed"
    evidence: TaskSource | None = None


class TaskSummary(BaseModel):
    """Only declared task facts and independent resident assignment state."""

    entry_id: str
    outcome: str
    outcome_truncated: bool = False
    href: str
    record_status: Literal["active", "archived"]
    due_date: str | None = None
    resident_assignment: AssignmentState
    assignment_readiness: AssignmentReadiness | None = None
    tracking: TaskTrackingView | None = None
    revision: int | None = None


class TaskPage(BaseModel):
    workspace_id: str
    items: list[TaskSummary]
    next_cursor: str | None = None


class TaskDraft(BaseModel):
    """Explicit tracking input, never assignment or an execution instruction."""

    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    track_id: str = Field(min_length=1, max_length=200)
    entry_type_id: str = Field(min_length=1, max_length=200)
    outcome: str = Field(min_length=1, max_length=2000)
    due_date: date | None = None
    notes: str = Field(default="", max_length=2000)

    @field_validator("due_date", mode="before")
    @classmethod
    def explicit_date(cls, value: Any) -> date | None:
        if value is None:
            return value
        if type(value) is date:
            return value
        if isinstance(value, str) and len(value) == 10:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        raise ValueError("Use an explicit ISO calendar date")


class TaskDestination(BaseModel):
    """A valid published type in an authorized writable track."""

    track_id: str
    track_title: str
    entry_type_id: str
    entry_type_name: str
    due_date_mapped: bool
    outcome_max_length: int
    initial_status: TaskStatus | None = None


class TaskDestinationPage(BaseModel):
    workspace_id: str
    items: list[TaskDestination]
    truncated: bool = False
