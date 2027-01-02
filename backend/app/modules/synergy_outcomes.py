"""Outcome and Guardrail are the only authoring entities in Synergy v2.

A native typed Entry owns its Guardrails. Their identity is local to this
Outcome. The enclosing Entry revision is the atomic disclosure boundary.
"""

from dataclasses import dataclass
from uuid import UUID

from app.modules.synergy_records import choice, field

OUTCOME = (
    "Outcomes",
    "Outcome",
    "Define the change you want, its context and its guardrails.",
)
CONTEXT = "synergy_context"
RULES = "guardrails"


def outcome_schema():
    """Define the native fields for one Outcome and its scoped Guardrails."""
    fields = [
        field(
            "target",
            "How will you know?",
            help_text="Optional. Describe what would count as success.",
        ),
        field(
            CONTEXT,
            "Context",
            "json",
            help_text="Choose the sources Synergy may consider for this outcome.",
        ),
        field(
            RULES,
            "Guardrails",
            "json",
            help_text="Set limits for this outcome. A guardrail cannot grant access.",
        ),
        choice(
            "stage", "Status", "Draft", "Active", "Paused", "Retired", required=True
        ),
        field(
            "review",
            "Review by",
            "date",
            help_text="Optional. Leave blank for ongoing monitoring.",
        ),
    ]
    return {
        "base_fields": {
            "title": {
                "label": "What outcome do you want?",
                "required": True,
                "order": 0,
            },
            "body": {"label": "Private notes", "order": len(fields) + 1},
        },
        "fields": [{**f, "order": i} for i, f in enumerate(fields, 1)],
    }


@dataclass(frozen=True)
class Guardrail:
    id: str
    rule: str


@dataclass(frozen=True)
class Outcome:
    context: tuple[str, ...]
    guardrails: tuple[Guardrail, ...]

    @classmethod
    def parse(cls, values) -> "Outcome":
        context = values.get(CONTEXT)
        if context is None:
            context = []
        if (
            not isinstance(context, list)
            or any(
                not isinstance(t, str)
                or not t.startswith("n.Track.")
                or not 9 <= len(t) <= 128
                or not t.isprintable()
                for t in context
            )
            or len(set(context)) != len(context)
        ):
            raise ValueError("Choose each context source once.")
        if not context and values.get("stage") == "Active":
            raise ValueError(
                "Select at least one authorized source before activating this outcome."
            )
        entries = values.get(RULES)
        if entries is None:
            entries = []
        if not isinstance(entries, list) or len(entries) > 12:
            raise ValueError("Use up to 12 short guardrails for this outcome.")
        if values.get("stage") == "Active" and not entries:
            raise ValueError(
                "Add a guardrail before activating this outcome, or save it as a draft."
            )
        rows: list[Guardrail] = []
        for row in entries:
            if not isinstance(row, dict) or set(row) != {"id", "rule"}:
                raise ValueError("Use Add guardrail to add a rule.")
            key = row["id"]
            try:
                if not isinstance(key, str) or str(UUID(key)) != key:
                    raise ValueError()
            except ValueError as exc:
                raise ValueError("Invalid guardrail identity.") from exc
            rule = row["rule"]
            if (
                not isinstance(rule, str)
                or not rule.isprintable()
                or not 1 <= len(rule.strip()) <= 180
            ):
                raise ValueError(
                    "Complete each guardrail in one line of up to 180 characters or remove it."
                )
            if any(
                prev.id == key or prev.rule.casefold() == rule.strip().casefold()
                for prev in rows
            ):
                raise ValueError("Each guardrail must be distinct.")
            rows.append(Guardrail(key, rule.strip()))
        return cls(tuple(sorted(context)), tuple(rows))


def single_scope(g):
    """Return the selected Outcome only for a grant scoped to a single revision."""
    snapshot = getattr(g, "goal_snapshot", None)
    if snapshot and len(snapshot) == 1 and "context" in snapshot[0]:
        return snapshot[0]
    return None


def partition(g):
    """Separate discovery progress by Outcome revision, retaining legacy cursor keys."""
    # Independent cursors. A changed guardrail or source set must also
    # reconsider older permitted observations without borrowing a prior run.
    row = single_scope(g)
    return ("outcome-v2", row["id"], row["version"]) if row else ()


def bindings(g):
    """Only exact, signed Track/type bindings. Old receipts retain their own IDs."""
    if getattr(g, "inputs", ()):
        return tuple((src.track, src.type_id, src.app) for src in g.inputs)
    return ((g.needs, g.need_type, g.app), (g.offers, g.offer_type, g.app))


def authorized_context(g, outcome):
    """Require a nonempty subset of enabled sources in the signed grant."""

    return bool(outcome.context) and set(outcome.context) <= {
        tid
        for enabled, (tid, _, _) in zip((g.policy.needs, g.policy.offers), bindings(g))
        if enabled
    }
