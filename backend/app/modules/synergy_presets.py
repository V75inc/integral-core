"""Compatibility data for existing signed installations. New purposes belong in scope.json."""

LINKED_PRESETS = frozenset({"resources.v1"})
DEFAULT = "operations.v1"
BUILTINS = {
    "operations.v1": {
        "title": "Match equipment requests to loans",
        "left": {
            "label": "Request",
            "plural": "requests",
            "context": "dispatch",
            "field": "equipment_needed",
            "amount": "units",
        },
        "right": {
            "label": "Loan",
            "plural": "loans",
            "context": "dispatch",
            "field": "equipment_available",
            "amount": "units",
        },
        "question": "Check the matching equipment and available quantity with the stock team before reserving anything.",
        "unit": "item",
        "notation": "plural",
        "markers": [{"label": "barcode reader", "icon": "scan"}],
    },
    "resources.v1": {
        "title": "Connect resource needs and offers",
        "left": {
            "label": "Request",
            "plural": "requests",
            "context": "goal",
            "field": "resource_requested",
            "amount": "units",
        },
        "right": {
            "label": "Offer",
            "plural": "offers",
            "context": "goal",
            "field": "resource_offered",
            "amount": "units",
        },
        "question": "Check availability and agree a next step with the people involved.",
        "unit": "unit",
    },
    "workshop.v1": {
        "title": "Connect workshops with volunteer skills",
        "left": {
            "label": "Request",
            "plural": "requests",
            "context": "initiative",
            "field": "skill_needed",
            "amount": "units",
        },
        "right": {
            "label": "Offer",
            "plural": "offers",
            "context": "initiative",
            "field": "hours_offered_for",
            "amount": "units",
        },
        "question": "Ask the volunteer team whether these hours are still available for the workshop.",
        "unit": "h",
        "notation": "suffix",
    },
}
