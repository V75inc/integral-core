"""Native Entry schemas for the four records of the Synergy loop.

Relations express working context only. Recording a plan, an acceptance or
a result does not grant authority, dispatch work or verify achievement.
"""

# Native Integral icon IDs keyed by purpose, independent of editable track titles.
TRACK_ICONS = {
    "goal": "target",
    "strategy": "compass",
    "action": "list-checks",
    "evidence": "file-stack",
}

TRACKS = {
    "goal": (
        "Goals",
        "Goal",
        "Describe the outcome you want and any limits on discovery.",
    ),
    "strategy": (
        "Strategies",
        "Strategy",
        "Compare possible approaches and the evidence behind each.",
    ),
    "action": (
        "Actions",
        "Action",
        "Record decisions, tests and what happened. This grants no authority to act.",
    ),
    "evidence": (
        "Evidence",
        "Evidence",
        "Trace observations to sources, including uncertainty and counterevidence.",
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


def choice(key, name, *options: str, required=False):
    """Record an explicit human assessment without a default."""
    return field(key, name, "select", enum=list(options), required=required)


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
    """Only an explicit Ready state makes an outcome eligible for review."""
    return {
        "goal": (
            "What outcome do you want?",
            "Private context",
            [
                field(
                    "focus",
                    "Intent and boundaries",
                    help_text="Optional. What matters or is out of scope? Up to 180 characters. This cannot grant access.",
                ),
                choice(
                    "stage",
                    "Discovery status",
                    "Draft",
                    "Ready",
                    "Paused",
                    "Retired",
                    required=True,
                ),
                field(
                    "target",
                    "Success measure",
                    help_text="Optional. Up to 180 characters.",
                ),
                field("review", "Review by", "date"),
            ],
        ),
        "strategy": (
            "Possible approach",
            "What connection makes this worth exploring? What could disprove it?",
            [
                link("goal", "Goal", "goal"),
                link("basis", "Evidence for or against", "evidence", many=True),
                choice(
                    "stage", "Decision", "Proposed", "Adopted", "Declined", "Superseded"
                ),
                field("decision", "Reason for the decision"),
            ],
        ),
        "action": (
            "Decision or test",
            "What did you decide or try? Recording this does not authorize execution.",
            [
                link("goal", "Goal", "goal"),
                link("strategy", "Approach", "strategy"),
                choice(
                    "stage",
                    "Status",
                    "Proposed",
                    "Decided",
                    "Accepted",
                    "In progress",
                    "Completed",
                    "Withdrawn",
                ),
                field("receipt", "Result or decision record"),
            ],
        ),
        "evidence": (
            "Observation",
            "What does the source show?",
            [
                field("source", "Source or reference", required=True),
                field("finding", "Connection or assumption being tested"),
                choice(
                    "bearing",
                    "Effect on the connection",
                    "Supports",
                    "Contradicts",
                    "Unclear",
                ),
                field("uncertainty", "Limits or uncertainty"),
                field("observed", "Observed on", "date"),
                link("goal", "Goal", "goal"),
                link("action", "Related test or decision", "action"),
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


def native_goal_schema():
    """Use native state transitions for a workspace that monitors Goals."""
    model = schema("goal")
    stage = next(x for x in model["fields"] if x["key"] == "stage")
    stage.update(
        name="Status",
        enum=["Draft", "Active", "Paused", "Retired"],
        help="Active goals guide discovery automatically. The owner’s outcome, intent and measure may be reviewed by the approved model. Private context stays here.",
    )
    return model
