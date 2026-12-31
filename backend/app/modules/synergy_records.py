"""Native Entry schemas for the four records of the Synergy loop.

Relations express working context only. Recording a plan, an acceptance or
a result does not grant authority, dispatch work or verify achievement.
"""

TRACKS = {
    "goal": (
        "Goals",
        "Goal",
        "Describe the change, how to measure it and when to review it.",
    ),
    "strategy": (
        "Strategies",
        "Strategy",
        "Compare approaches and document the version people chose.",
    ),
    "action": (
        "Actions",
        "Action",
        "Record the steps people agree to take and what they did.",
    ),
    "evidence": (
        "Evidence",
        "Evidence",
        "Track observations, sources and uncertainty against a goal.",
    ),
}


def field(key, name, kind="text", *, required=False, help_text="", **extra):
    """Declare a stable field identity for native Entry forms."""
    return {
        "id": "synergy-" + key,
        "key": key,
        "name": name,
        "type": kind,
        "required": required,
        "help": help_text,
        **extra,
    }


def choice(key, name, *options: str):
    """Record an explicit human assessment without a default."""
    return field(key, name, "select", enum=list(options), required=True)


def link(key, name, role, *, required=False, many=False):
    """Restrict a native Entry relation to the indicated record type."""
    track, entry, _ = TRACKS[role]
    return field(
        key,
        name,
        "relation",
        required=required,
        relation={
            "target": "entry",
            "target_track_types": [track],
            "target_entry_types": [entry],
            "many": many,
        },
    )


def schemas():
    """Use one native editor per record. No owner or decision is preselected."""
    return {
        "goal": (
            "What should change?",
            "Context and constraints",
            [
                field("beneficiaries", "Who should benefit?", required=True),
                field("steward", "Accountable person or team", required=True),
                field(
                    "baseline", "Starting point or plan to measure it", required=True
                ),
                field(
                    "target",
                    "How will you know it worked?",
                    required=True,
                    help_text="Give a measurable target and time window. Use up to 180 characters.",
                ),
                field("review", "Review by", "date", required=True),
                field(
                    "focus",
                    "What should Synergy look for?",
                    help_text="Optional. Describe useful leads in up to 180 characters. Leave private details out.",
                ),
                choice(
                    "stage", "Discovery status", "Draft", "Ready", "Paused", "Retired"
                ),
            ],
        ),
        "strategy": (
            "Proposed approach",
            "Why it might work and what could go wrong",
            [
                link("goal", "Goal", "goal", required=True),
                field("version", "Version", required=True),
                link(
                    "basis", "Supporting or conflicting evidence", "evidence", many=True
                ),
                choice(
                    "stage", "Decision", "Proposed", "Adopted", "Declined", "Superseded"
                ),
                field(
                    "decision",
                    "Decision record",
                    help_text="Record who decided, when and why. Create a new version to revise the approach.",
                ),
            ],
        ),
        "action": (
            "Next step",
            "Scope and completion criteria",
            [
                link("strategy", "Strategy version", "strategy", required=True),
                field("responsible", "Responsible person or team", required=True),
                choice(
                    "stage",
                    "Progress",
                    "Proposed",
                    "Accepted",
                    "In progress",
                    "Completed",
                    "Withdrawn",
                ),
                field("due", "Due date", "date"),
                field(
                    "receipt",
                    "Commitment or completion record",
                    help_text="Record the person's own confirmation or what was delivered.",
                ),
            ],
        ),
        "evidence": (
            "Observation",
            "Details and limitations",
            [
                link("goal", "Goal assessed", "goal", required=True),
                link("action", "Related action", "action"),
                field("observed", "Observed on", "date", required=True),
                field("source", "Source or reference", required=True),
                field(
                    "finding",
                    "What changed relative to the starting point?",
                    required=True,
                ),
                choice(
                    "strength",
                    "Assessment",
                    "Reported",
                    "Checked",
                    "Inconclusive",
                    "Disputed",
                    "Withdrawn",
                ),
                link("corrects", "Corrects earlier evidence", "evidence"),
            ],
        ),
    }


def schema(role):
    """Set the native form order and give each record a clear title prompt."""
    title, body, fields = schemas()[role]
    return {
        "base_fields": {
            "title": {"label": title, "required": True, "order": 0},
            "body": {"label": body, "order": len(fields) + 1},
        },
        "fields": [{**f, "order": i} for i, f in enumerate(fields, 1)],
    }
