"""Pure Synergy evaluation. No UI, database, network, scheduler or executable profile code."""

import re
import unicodedata
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.modules.synergy_presets import BUILTINS, DEFAULT

PURPOSE_PATTERN = r"^[a-z][a-z0-9-]{0,47}\.v[1-9][0-9]{0,3}$"
PurposeId = Annotated[str, Field(pattern=PURPOSE_PATTERN)]
Key = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")]
Label = Annotated[str, Field(min_length=1, max_length=64)]


class Data(BaseModel):
    """The signed profile is data only. Do not interpret user input as instructions."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def text(cls, value) -> object:
        """Keep identifiers and user-facing strings unambiguous."""
        if isinstance(value, str) and (
            value.strip() != value or not value.isprintable()
        ):
            raise ValueError("Invalid profile text")
        return value


class Source(Data):
    """Map one authorized stream to evidence. Never read paths or arbitrary attributes."""

    label: Label
    plural: Label
    field: Key | Literal["@title", "@body"]
    context: Key | None = None
    amount: Key | None = None

    @model_validator(mode="after")
    def distinct(self):
        """Disallow circular derived fields and accidental type reuse."""
        keys = [k for k in (self.field, self.amount, self.context) if k]
        if len(set(keys)) != len(keys) or any(k.startswith("synergy_") for k in keys):
            raise ValueError("Use distinct original fields")
        return self


def words(text):
    """Canonicalize words, retaining boundaries. Never evaluate a supplied pattern."""
    return (
        " "
        + " ".join(
            re.findall(r"[\w+#]+", unicodedata.normalize("NFKC", text).casefold())
        )
        + " "
    )


class Concept(Data):
    """A bounded local vocabulary. Both streams must supply explicit evidence."""

    label: Label
    left: tuple[Label, ...] = Field(min_length=1, max_length=12)
    right: tuple[Label, ...] = Field(min_length=1, max_length=12)
    exclude: tuple[Label, ...] = Field(default=(), max_length=12)

    @field_validator("left", "right", "exclude", mode="before")
    @classmethod
    def phrases(cls, values) -> tuple[str, ...]:
        """Only literal whole words or phrases. Empty phrases must never match."""
        if not isinstance(values, (list, tuple)) or any(
            type(s) is not str or not s.isprintable() or not words(s).strip()
            for s in values
        ):
            raise ValueError("Invalid vocabulary")
        return tuple(values)


class Marker(Data):
    """Map a known concept to a safe, local icon. Never accept SVG or a URL."""

    label: Label
    icon: Literal[
        "education",
        "computer",
        "network",
        "work",
        "presentation",
        "scan",
        "document",
        "people",
    ]


class Purpose(Data):
    """A relation between two streams with optional context, quantity and vocabulary."""

    title: str = Field(min_length=1, max_length=100)
    left: Source
    right: Source
    question: str = Field(min_length=1, max_length=240)
    unit: Label | None = None
    markers: tuple[Marker, ...] = Field(default=(), max_length=32)
    notation: Literal["plain", "plural", "suffix"] = "plain"
    concepts: tuple[Concept, ...] = Field(default=(), max_length=20)

    @field_validator("concepts", "markers", mode="before")
    @classmethod
    def freeze(cls, values) -> object:
        """Accept JSON arrays without leaving mutable caller state."""
        return tuple(values) if isinstance(values, list) else values

    @model_validator(mode="after")
    def compatible(self):
        """Do not silently switch from qualitative to numeric or discard context."""
        if bool(self.left.amount) != bool(self.right.amount) or bool(
            self.left.amount
        ) != bool(self.unit):
            raise ValueError("Both sources must use the same measure")
        if (
            bool(self.left.context) != bool(self.right.context)
            or self.left.label == self.right.label
        ):
            raise ValueError("Incompatible sources")
        if (
            any(x.field.startswith("@") for x in (self.left, self.right))
            and not self.concepts
        ):
            raise ValueError("Text requires an explicit vocabulary")
        if len({m.label for m in self.markers}) != len(self.markers) or (
            not self.unit and self.notation != "plain"
        ):
            raise ValueError("Inconsistent presentation")
        if len({c.label for c in self.concepts}) != len(self.concepts):
            raise ValueError("Concept labels must be distinct")
        return self

    def subject(self, role, raw):
        """Extract at most one unambiguous concept. Never return the underlying prose."""
        if not self.concepts:
            return raw if valid_text(raw, 64) else None
        if type(raw) is not str or not 1 <= len(raw) <= 8192:
            return None
        text = words(raw)
        hits = [
            c.label
            for c in self.concepts
            if any(
                words(term) in text for term in (c.left if role == "need" else c.right)
            )
            and not any(words(term) in text for term in c.exclude)
        ]
        return hits[0] if len(hits) == 1 else None

    def marker(self, subject):
        """Only return the icon for this authorized result."""
        return next((m.icon for m in self.markers if m.label == subject), None)

    def display(self):
        """Return presentation labels only, never the private vocabulary or selectors."""
        return {
            "title": self.title,
            "left": self.left.label,
            "right": self.right.label,
            "pluralLeft": self.left.plural,
            "pluralRight": self.right.plural,
            "unit": self.unit,
            "question": self.question,
            "notation": self.notation,
        }

    # Compatibility accessors for existing typed Track producers.
    @property
    def goal(self):
        """Original context key."""
        return self.left.context

    @property
    def needs(self):
        """Original primary key."""
        return self.left.field

    @property
    def offers(self):
        """Original related key."""
        return self.right.field


PURPOSES = {name: Purpose.model_validate(value) for name, value in BUILTINS.items()}


def valid_text(value, limit):
    """A bounded identifier or label, never a wildcard."""
    return (
        type(value) is str
        and value.strip() == value
        and value.isprintable()
        and 0 < len(value) <= limit
    )


@dataclass(frozen=True)
class Evidence:
    """Canonical fact. Role codes identify input ports, independent of displayed roles."""

    id: str
    revision: str
    role: str
    goal: str
    resource: str
    units: int | None
    alias: str = ""
    measured: bool = True


def observe_input(
    spec,
    role,
    *,
    identity,
    revision,
    objective,
    fields,
    title,
    body,
    aliases=None,
    review_alias=False,
):
    """Normalize an already authorized input under its immutable purpose."""
    if role not in {"need", "offer"} or not isinstance(fields, dict):
        return None
    side = spec.left if role == "need" else spec.right
    context = fields.get(side.context) if side.context else objective
    if not valid_text(context, 64 if side.context else 128):
        return None
    raw = (
        title
        if side.field == "@title"
        else body if side.field == "@body" else fields.get(side.field)
    )
    subject = spec.subject(role, raw)
    if not subject:
        return None
    amount = fields.get(side.amount) if side.amount else None
    if side.amount and (type(amount) is not int or not 1 <= amount <= 1_000_000):
        return None
    aliases = aliases or {}
    term = aliases.get(subject, subject)
    return Evidence(
        identity,
        revision,
        role,
        context,
        term,
        amount,
        subject if review_alias and subject in aliases else "",
        bool(side.amount),
    )


def fits(a: Evidence | None, b: Evidence | None, spare: int = 0) -> bool:
    """Check context, subject and optional measure. Graph authorization is independent."""
    if type(spare) is not int or not 0 <= spare <= 100 or not a or not b:
        return False
    if (
        a.role != "need"
        or b.role != "offer"
        or a.id == b.id
        or a.measured != b.measured
    ):
        return False
    if (a.goal, a.resource) != (b.goal, b.resource):
        return False
    for e in (a, b):
        if not all(valid_text(x, 128) for x in (e.id, e.revision, e.goal, e.resource)):
            return False
        if e.measured and (type(e.units) is not int or not 1 <= e.units <= 1_000_000):
            return False
    if not a.measured:
        return spare == 0 and a.units is None and b.units is None
    return b.units >= a.units + spare


class GoalGuidance(BaseModel):
    """Bound to an outcome so reordering cannot silently transfer its constraints."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    outcome: str = Field(min_length=5, max_length=180)
    priorities: str = Field(default="", max_length=180, exclude_if=lambda v: not v)
    measure: str = Field(default="", max_length=180, exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def validate_guidance(self):
        if not (self.priorities or self.measure) or any(
            value and (not value.isprintable() or value != value.strip())
            for value in (self.priorities, self.measure)
        ):
            raise ValueError("Use single-line guidance for this outcome")
        return self


class Policy(BaseModel):
    """Closed opt-in policy. A request never self-issues a grant."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    enabled: bool = False
    purpose: PurposeId = DEFAULT
    goal_track: str = Field(default="", max_length=128, exclude_if=lambda v: not v)
    intent: str = Field(default="", max_length=280)
    # Guidance is independent of model authorization, observed resources and execution.
    # Preserve the wire shape of every previously signed policy when unset.
    priorities: str = Field(default="", max_length=180, exclude_if=lambda v: not v)
    measure: str = Field(default="", max_length=180, exclude_if=lambda v: not v)
    # Extra outcomes are part of the same reviewed policy and source boundary.
    # Do not change the serialized shape of existing single-purpose receipts.
    parallel_goals: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)

    parallel_guidance: tuple[GoalGuidance, ...] = Field(
        default=(), exclude_if=lambda v: not v
    )

    @field_serializer("parallel_guidance")
    def guidance_json(self, value):
        return [row.model_dump() for row in value]

    @field_validator("parallel_goals", "parallel_guidance", mode="before")
    @classmethod
    def goal_tuple(cls, value) -> object:
        return tuple(value) if isinstance(value, list) else value

    @field_serializer("parallel_goals")
    def goals_json(self, value):
        return list(value)

    # A workspace cannot lift the independently signed operator ceiling.
    daily_reviews: Literal[1, 2, 3, 4, "unlimited"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    cloud_review: bool = False
    watch_sources: bool = False
    # A new autonomous follow-up is opt-in even on an existing source grant.
    revisit: bool = Field(default=False, exclude_if=lambda v: not v)
    identity: Literal["scoped-reviewer"] = "scoped-reviewer"
    needs: bool = False
    offers: bool = False
    suggest: bool = False
    spare: int = Field(default=0, ge=0, le=100)
    chat: bool = False
    inbox: bool = False
    first: Literal["chat", "inbox"] = "chat"
    operation: Literal["none", "flag", "reserve"] = "none"
    execute: bool = False
    dry_run: bool = True
    external: Literal[False] = False

    @model_validator(mode="after")
    def limits(self):
        """Fail closed before registering any recurring work."""
        if self.goal_track and (
            not self.goal_track.startswith("n.Track.")
            or self.purpose != "discover.v1"
            or self.intent
            or self.priorities
            or self.measure
            or self.parallel_goals
            or self.parallel_guidance
            or self.chat
            or self.inbox
            or self.execute
            or self.operation != "none"
        ):
            raise ValueError(
                "A private Goals track replaces inline purposes, never grants actions"
            )
        if self.daily_reviews is not None and (
            self.purpose != "discover.v1" or self.chat or self.inbox or self.execute
        ):
            raise ValueError("A review limit is only available in the private Field")
        if self.parallel_guidance:
            covered = {row.outcome for row in self.parallel_guidance}
            if len(covered) != len(self.parallel_guidance) or not covered.issubset(
                self.parallel_goals
            ):
                raise ValueError(
                    "Each constraint must belong to exactly one active goal"
                )
        if self.parallel_goals:
            goals = (self.intent, *self.parallel_goals)
            if (
                self.purpose != "discover.v1"
                or self.chat
                or self.execute
                or self.inbox
                or len({x.casefold() for x in goals}) != len(goals)
                or any(
                    not x.isprintable() or x.strip() != x or not 5 <= len(x) <= 180
                    for x in self.parallel_goals
                )
                or not self.intent.strip()
            ):
                raise ValueError("Use distinct private discovery goals")
        if self.revisit and (self.purpose != "discover.v1" or not self.watch_sources):
            raise ValueError("Follow-up requires an approved discovery source")
        for part in (self.priorities, self.measure):
            if part and (
                self.purpose != "discover.v1"
                or not part.isprintable()
                or part != part.strip()
            ):
                raise ValueError("Use a single line of discovery guidance")
        if self.enabled and not (
            self.suggest
            and (
                (self.needs or self.offers)
                if self.watch_sources
                else (self.needs and self.offers)
            )
        ):
            raise ValueError("Select the required sources and allow suggestions")
        if (self.chat and not self.enabled) or self.external:
            raise ValueError("Unavailable delivery capability")
        if self.execute and self.operation == "none":
            raise ValueError("Choose one scoped operation")
        if not self.dry_run and not self.execute:
            raise ValueError("No action grant")
        return self


def choose_channel(
    policy: Policy,
    grants: frozenset[str],
    *,
    claimed: bool = False,
    uncertain: bool = False,
) -> str | None:
    """A pending or ambiguous delivery excludes every other route."""
    if not policy.enabled or not policy.suggest or claimed or uncertain:
        return None
    order = ("chat", "inbox") if policy.first == "chat" else ("inbox", "chat")
    return next((c for c in order if getattr(policy, c) and c in grants), None)


def action(policy: Policy, allowed: frozenset[str]) -> str:
    """Plan only. Resource admission and transactional execution belong to Core."""
    if not policy.enabled or policy.operation == "none":
        return "none"
    if not policy.execute or policy.operation not in allowed:
        return "denied"
    if policy.dry_run:
        return "preview"
    if policy.operation == "reserve":
        return "approval_required"
    return "flag"
