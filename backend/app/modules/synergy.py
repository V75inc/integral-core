"""Synergy: deterministic purpose evaluation. No UI, database, network or scheduler."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


@dataclass(frozen=True)
class Purpose:
    """Only explicitly mapped need and offer fields carry operational meaning."""

    goal: str
    needs: str
    offers: str
    question: str


PURPOSES = {
    "operations.v1": Purpose(
        "dispatch",
        "equipment_needed",
        "equipment_available",
        "Check the matching equipment and available quantity with the stock team before reserving anything.",
    ),
    "resources.v1": Purpose(
        "goal",
        "resource_requested",
        "resource_offered",
        "Check availability and agree a next step with the people involved.",
    ),
    "workshop.v1": Purpose(
        "initiative",
        "skill_needed",
        "hours_offered_for",
        "Ask the volunteer team whether these hours are still available for the workshop.",
    ),
}


@dataclass(frozen=True)
class Evidence:
    """One typed, authorized, current observation at a specific revision."""

    id: str
    revision: str
    role: str
    goal: str
    resource: str
    units: int
    alias: str = ""


def fits(a: Evidence | None, b: Evidence | None, spare: int = 0) -> bool:
    """Require complementary claims in a single purpose and unit convention."""
    if type(spare) is not int or not 0 <= spare <= 100:
        return False
    for e in (a, b):
        if not e or type(e.units) is not int or not 0 < e.units <= 1_000_000:
            return False
        if not all(
            type(x) is str and x.strip() == x and 0 < len(x) <= 128
            for x in (e.id, e.revision, e.goal, e.resource)
        ):
            return False
    return bool(
        a
        and b
        and a.id != b.id
        and a.role == "need"
        and b.role == "offer"
        and (a.goal, a.resource) == (b.goal, b.resource)
        and b.units >= a.units + spare
    )


class Policy(BaseModel):
    """Closed opt-in policy. A request never self-issues a grant."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    enabled: bool = False
    purpose: Literal["operations.v1", "workshop.v1", "resources.v1"] = "operations.v1"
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
        if self.enabled and not (self.needs and self.offers and self.suggest):
            raise ValueError("Both sources and suggestion permission are required")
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
