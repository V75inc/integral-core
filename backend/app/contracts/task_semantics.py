"""Opt-in, versioned task semantics for a published EntryType."""

from typing import Annotated, Any, Literal, Mapping, Sequence

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

RESIDENT_ASSIGNMENT_CHANGED = "entry.resident_assignment.changed"
RESIDENT_ASSIGNMENT_SETTINGS_CHANGED = "workspace.resident_assignment_settings.changed"

FieldId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TitleOutcome(BaseModel):
    """Read the task outcome from the platform title."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source: Literal["title"]


class FieldOutcome(BaseModel):
    """Read the task outcome from a stable custom-field identity."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source: Literal["field"]
    field_id: FieldId


TaskStatus = Literal[
    "proposed", "open", "in_progress", "blocked", "completed", "cancelled"
]


class TaskCompletionEvidence(BaseModel):
    """One explicit supporting Entry and exact typed source-field predicate."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    relation_field_id: FieldId
    source_field_id: FieldId
    equals: StrictBool | StrictInt | StrictStr


class TaskTracking(BaseModel):
    """Map domain-specific values to tracking states, not execution authority."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status_field_id: FieldId
    status_map: Annotated[
        dict[StrictStr, TaskStatus], Field(min_length=1, max_length=32)
    ]
    initial_value: StrictStr
    owner_field_id: FieldId | None = None
    project_field_id: FieldId | None = None
    blocker_field_id: FieldId | None = None
    completion_evidence: TaskCompletionEvidence | None = None

    @model_validator(mode="after")
    def initial_tracking_only(self) -> "TaskTracking":
        """Capture starts in a declared non-terminal, unassigned tracking state."""
        if self.status_map.get(self.initial_value) not in {"proposed", "open"}:
            raise ValueError("initial task status must map to proposed or open")
        return self


class TaskSemantics(BaseModel):
    """Map task inputs without granting assignment or execution authority."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1, 2]
    outcome: Annotated[TitleOutcome | FieldOutcome, Field(discriminator="source")]
    acceptance_criteria_field_id: FieldId | None = None
    due_date_field_id: FieldId | None = None
    dependencies_field_id: FieldId | None = None
    tracking: TaskTracking | None = None

    @model_validator(mode="after")
    def validate_tracking_version(self) -> "TaskSemantics":
        """Keep version 1 unchanged; version 2 requires explicit tracking."""
        if (self.version == 2) != (self.tracking is not None):
            raise ValueError(
                "tracking must be declared exactly for task semantics version 2"
            )
        return self

    @field_validator("version", mode="before")
    @classmethod
    def require_integer_version(cls, value: Any) -> Any:
        """Reject boolean and string aliases for the wire version."""
        if type(value) is not int:
            raise ValueError("task semantics version must be an integer")
        return value


def validate_task_semantics(
    raw: Any, fields: Sequence[Mapping[str, Any]]
) -> TaskSemantics:
    """Resolve declared field IDs exactly once against normalized fields."""
    semantics = TaskSemantics.model_validate(raw)
    outcome_id = (
        semantics.outcome.field_id
        if isinstance(semantics.outcome, FieldOutcome)
        else None
    )
    roles = (
        ("outcome", outcome_id, {"text"}),
        (
            "acceptance criteria",
            semantics.acceptance_criteria_field_id,
            {"text"},
        ),
        ("due date", semantics.due_date_field_id, {"date"}),
        ("dependencies", semantics.dependencies_field_id, {"relation"}),
    )
    tracking = semantics.tracking
    if tracking:
        roles += (
            ("status", tracking.status_field_id, {"select"}),
            ("owner", tracking.owner_field_id, {"relation"}),
            ("project", tracking.project_field_id, {"relation"}),
            ("blocker", tracking.blocker_field_id, {"text"}),
            (
                "completion evidence",
                (
                    tracking.completion_evidence.relation_field_id
                    if tracking.completion_evidence
                    else None
                ),
                {"relation"},
            ),
        )
        declared_ids = [fid for _, fid, _ in roles if fid is not None]
        if len(declared_ids) != len(set(declared_ids)):
            raise ValueError("tracking roles must reference distinct field identities")
    for role, field_id, types in roles:
        if field_id is None:
            continue
        matching = [field for field in fields if field.get("id") == field_id]
        if len(matching) != 1 or matching[0].get("type") not in types:
            raise ValueError(f"{role} must reference one field of the declared type")
        if role == "status":
            enum = matching[0].get("enum")
            if (
                not isinstance(enum, list)
                or any(type(value) is not str for value in enum)
                or len(enum) != len(set(enum))
                or set(enum) != set(tracking.status_map)
            ):
                raise ValueError(
                    "status_map must map every declared select option exactly"
                )
        if role in {"dependencies", "owner", "project", "completion evidence"}:
            relation = matching[0].get("relation")
            if not isinstance(relation, Mapping) or relation.get("target") != "entry":
                raise ValueError(f"{role} must reference an Entry relation field")
            if role != "dependencies" and relation.get("many"):
                raise ValueError(f"{role} must reference a single Entry relation field")
    return semantics
