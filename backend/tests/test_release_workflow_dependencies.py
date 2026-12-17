"""Keep publication and release tags bound to declared, verified source jobs."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

pytestmark = [pytest.mark.unit, pytest.mark.smoke]


@pytest.mark.parametrize("filename", ["publish-pypi.yml", "publish-testpypi.yml"])
def test_release_job_context_references_have_direct_dependencies(filename: str) -> None:
    """Implicit dependencies do not populate the GitHub Actions needs context."""
    root = Path(__file__).resolve().parents[2]
    jobs = yaml.safe_load((root / ".github/workflows" / filename).read_text())["jobs"]
    missing = []
    for job_name, job in jobs.items():
        dependencies = job.get("needs", [])
        if isinstance(dependencies, str):
            dependencies = [dependencies]
        referenced = set(re.findall(r"\bneeds\.([\w-]+)\.", json.dumps(job)))
        missing.extend(
            f"{job_name} references undeclared dependency {name}"
            for name in sorted(referenced - set(dependencies))
        )
    assert not missing, "\n".join(missing)


def test_stacked_pull_requests_run_ci_and_distribution_gate() -> None:
    """Stacked target branches receive CI and portable source qualification."""
    root = Path(__file__).resolve().parents[2]
    ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
    triggers = ci.get("on", ci.get(True))
    assert "branches" not in triggers["pull_request"]
    assert "branches-ignore" not in triggers["pull_request"]
    steps = ci["jobs"]["artifact-boundary"]["steps"]
    assert any(step.get("uses", "").startswith("actions/setup-node@") for step in steps)
    assert any(step.get("run") == "make verify-independent-artifacts" for step in steps)
    makefile = (root / "Makefile").read_text()
    for target in ("verify", "verify-independent-artifacts"):
        prerequisites = re.search(rf"^{target}: (.+)$", makefile, re.MULTILINE)
        assert prerequisites and "verify-distribution" in prerequisites.group(1).split()


def test_final_release_qualification_uses_current_full_ci() -> None:
    """The release policy separates current full qualification from smoke."""
    import shutil
    import subprocess

    if not shutil.which("jq"):
        pytest.skip("jq required for workflow filter contract")
    root = Path(__file__).resolve().parents[2]
    workflow = yaml.safe_load((root / ".github/workflows/publish-pypi.yml").read_text())
    step = workflow["jobs"]["qualify-source"]["steps"][0]["run"]
    assert "--branch main" in step
    match = re.search(r"jq -e --arg sha .*? '(.*?)'\n", step, re.DOTALL)
    assert match
    sha = "a" * 40

    def run_record(event, conclusion, sequence, status="completed"):
        return {
            "headSha": sha,
            "event": event,
            "status": status,
            "conclusion": conclusion,
            "createdAt": f"2026-12-08T10:{sequence:02d}:00Z",
            "databaseId": sequence,
        }

    push = run_record("push", "success", 1)
    nightly = run_record("schedule", "success", 2)
    manual = run_record("workflow_dispatch", "success", 3)
    current_failure = run_record("schedule", "failure", 4)
    current_pending = run_record("schedule", "", 5, "in_progress")
    cases = [
        ([], False),
        ([push], False),
        ([push, nightly], True),
        ([manual, push], True),
        ([push, nightly, current_failure], False),
        ([push, nightly, current_pending], False),
    ]
    for runs, accepted in cases:
        actual = subprocess.run(
            ["jq", "-e", "--arg", "sha", sha, match.group(1)],
            input=json.dumps(runs),
            text=True,
            capture_output=True,
            check=False,
        )
        assert (actual.returncode == 0) is accepted


def test_dispatch_has_full_suite_and_approval_is_independent() -> None:
    """Manual CI runs the full lane and cannot itself approve a PR."""
    root = Path(__file__).resolve().parents[2]
    directory = root / ".github/workflows"
    ci = yaml.safe_load((directory / "ci.yml").read_text())
    steps = ci["jobs"]["test-backend-smoke"]["steps"]
    full = next(
        step for step in steps if step.get("env", {}).get("INTEGRAL_RUN_SLOW_TESTS")
    )
    assert "workflow_dispatch" in full["if"]
    assert "schedule" in full["if"]
    workflow = yaml.safe_load((directory / "auto-approve.yml").read_text())
    assert workflow["permissions"] == {}
    assert "createReview" not in json.dumps(workflow)
    policy = json.loads((root / ".github/branch-protection.json").read_text())
    rules = policy["protection"]
    assert (
        rules["required_pull_request_reviews"]["required_approving_review_count"] == 1
    )
    assert rules["required_pull_request_reviews"]["dismiss_stale_reviews"] is True
    assert rules["required_status_checks"]["strict"] is True
