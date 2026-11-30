"""Public maintenance receipt formatting (no recovery effects)."""

from app.cli import _runtime_result_lines


def test_checkpoint_has_its_own_receipt_shape():
    lines = _runtime_result_lines(
        "checkpoint",
        {"generation": 3, "digest": "checkpoint-digest", "file": "review.json"},
    )
    assert lines == [
        "Integral: checkpoint created",
        "Generation: 3",
        "Digest: checkpoint-digest",
        "File: review.json",
    ]


def test_recovery_review_summarizes_without_authority_inventory():
    lines = _runtime_result_lines(
        "recovery-review",
        {
            "mode": "checkpoint",
            "complete": False,
            "review_digest": "review-digest",
            "restored_authority": {"node": ["not printed"]},
        },
    )
    assert lines == [
        "Integral: recovery review",
        "Mode: checkpoint",
        "Complete: False",
        "Review digest: review-digest",
        "Use --json to inspect the complete review before applying it.",
    ]


def test_recovery_apply_preserves_receipt_without_state():
    lines = _runtime_result_lines(
        "recovery-apply",
        {
            "status": "reviewed",
            "mode": "checkpoint",
            "review_digest": "review-digest",
            "receipt_id": "receipt-id",
            "reviewed_at": "timestamp",
        },
    )
    assert lines == [
        "Integral: recovery receipt",
        "Status: reviewed",
        "Mode: checkpoint",
        "Review digest: review-digest",
        "Receipt id: receipt-id",
        "Reviewed at: timestamp",
    ]


def test_ordinary_runtime_status_output_unchanged():
    assert _runtime_result_lines(
        "status", {"state": "ready", "web_url": "http://localhost"}
    ) == [
        "Integral: ready",
        "Web url: http://localhost",
    ]


def test_checkpoint_text_and_json_cli_dispatch(monkeypatch, tmp_path, capsys):
    import json

    from app import cli, local_runtime

    receipt = {"generation": 1, "digest": "checkpoint-digest", "file": "review.json"}
    calls = []

    def receipt_only(home, command, arguments):
        calls.append((home, command, arguments))
        return receipt

    monkeypatch.setattr(local_runtime, "recovery_maintenance", receipt_only)
    args = [
        "checkpoint",
        "--home",
        str(tmp_path),
        "--checkpoint-directory",
        str(tmp_path / "checkpoint"),
    ]
    assert cli.main(args) == 0
    assert "Digest: checkpoint-digest" in capsys.readouterr().out
    assert cli.main([*args, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == receipt
    assert len(calls) == 2
