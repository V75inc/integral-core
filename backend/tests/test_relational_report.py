"""Deterministic evidence formatting independent of a model's prose."""

from app.services.relational_report import render_relational_report


def test_unavailable_recall_has_no_claims():
    """Unavailable results never render residual claims."""
    assert (
        render_relational_report(
            {
                "coverage": "changed_during_read",
                "records": [{"title": "Unexpected old data"}],
            }
        )
        == "A source changed during the read. No facts established. Try a narrower subject or current record read."
    )


def test_report_uses_canonical_links_and_distinct_candidate_labels():
    """Render admitted identifiers with literal record and quote labels."""
    result = {
        "coverage": "bounded_lexical_history_and_current_graph",
        "records": [
            {"entry_id": "n.Entry.b", "title": "Mira [Sol]", "href": "/wrong"},
            {"entry_id": "n.Entry.a", "title": "Mira [Sol]", "href": "/wrong"},
            {"entry_id": "n.Entry.c", "title": "Venue brief"},
        ],
        "subjects": [
            {
                "subject": "Mira Sol",
                "candidate_entry_ids": ["n.Entry.b", "n.Entry.a"],
                "ambiguous_identity": True,
                "historical_statements": [
                    {
                        "date": "2026-12-01",
                        "href": "/agent?thread=n.ChatThread.a",
                        "quote": "Old promise [note](other)",
                        "excerpt": False,
                    },
                    {
                        "date": "2026-12-01",
                        "href": "/unrelated",
                        "quote": "Unverified source",
                        "excerpt": False,
                    },
                ],
            },
            {
                "subject": "venue brief commitments",
                "candidate_entry_ids": [],
                "ambiguous_identity": False,
                "historical_statements": [],
            },
        ],
        "relationships": [
            {
                "source_id": "n.Entry.c",
                "target_id": "n.Entry.a",
                "role": "task_owner_record",
                "label": "Owner",
            },
        ],
        "tasks": [
            {
                "entry_id": "n.Entry.c",
                "domain_status": "working",
                "due_date": "2026-12-14",
                "dependency_state": "blocked",
                "completion": "not_claimed",
                "completion_evidence": None,
                "blocker": "Await approval",
            }
        ],
    }
    report = render_relational_report(result)
    assert r"[Candidate 1: Mira \[Sol\]](/entries/n.Entry.a)" in report
    assert r"[Candidate 2: Mira \[Sol\]](/entries/n.Entry.b)" in report
    assert "no direct title candidate shown; related records may appear below" in report
    assert "declares owner" in report and "current deadline 2026-12-14" in report
    assert "Historical conversation statements (not current facts)" in report
    assert "/agent?thread=n.ChatThread.a)" in report
    assert r"\[note\]\(other\)" in report
    assert "/wrong" not in report and "Unverified source" not in report


def test_report_over_budget_does_not_release_partial_claims():
    """The display budget does not truncate a citation or partial fact."""
    result = {
        "coverage": "bounded_lexical_history_and_current_graph",
        "records": [],
        "subjects": [
            {
                "subject": "x" * 12001,
                "candidate_entry_ids": [],
                "ambiguous_identity": False,
                "historical_statements": [],
            }
        ],
        "relationships": [],
        "tasks": [],
    }
    assert render_relational_report(result).startswith(
        "The evidence exceeded the recall budget."
    )
