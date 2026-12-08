"""Render bounded relational evidence without model-written claims or destinations."""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import quote

ENTRY_ID = re.compile(r"n\.Entry\.[A-Za-z0-9_-]+")
THREAD_PATH = re.compile(r"/agent\?thread=n\.ChatThread\.[A-Za-z0-9_-]+")
SUCCESS = "bounded_lexical_history_and_current_graph"
MAX_REPORT_BYTES = 12000
ROLE_LABELS = {
    "task_owner_record": "declares owner",
    "task_project_record": "declares project",
    "task_dependency": "depends on",
    "task_evidence_record": "links supporting evidence (not proof of completion)",
}


def _literal(value: str) -> str:
    # Treat record content as text, not Markdown or HTML instructions/links.
    return (
        re.sub(r"([\\`*_{}\[\]()<>#+.!|~])", r"\\\1", str(value))
        .replace("\n", " ")
        .replace("\r", " ")
    )


def _entry_link(entry_id: str, label: str) -> str:
    safe = _literal(label)
    if not ENTRY_ID.fullmatch(entry_id):
        return safe
    return f"[{safe}](/entries/{quote(entry_id, safe='')})"


def render_relational_report(result: dict) -> str:
    """Render only the current admitted result, never the model's answer."""
    if result.get("coverage") != SUCCESS:
        reason = {
            "changed_during_read": "A source changed during the read.",
            "timeout": "The bounded recall timed out.",
            "budget_exceeded": "The evidence exceeded the recall budget.",
        }.get(result.get("coverage"), "Current evidence is unavailable.")
        return (
            reason
            + " No facts established. Try a narrower subject or current record read."
        )

    records = {r["entry_id"]: r["title"] for r in result["records"]}
    titles = Counter(title.casefold() for title in records.values())
    ordinals: Counter = Counter()
    labels = {}
    for eid, title in sorted(records.items()):
        folded = title.casefold()
        ordinals[folded] += 1
        labels[eid] = (
            f"Candidate {ordinals[folded]}: {title}" if titles[folded] > 1 else title
        )

    def link(eid: str) -> str:
        return _entry_link(eid, labels[eid])

    connection_counts = Counter(
        eid
        for relation in result["relationships"]
        for eid in (relation["source_id"], relation["target_id"])
    )
    lines = ["## Current workspace evidence"]
    for group in result["subjects"]:
        subject = _literal(group["subject"])
        candidates = [eid for eid in group["candidate_entry_ids"] if eid in labels]
        if group["ambiguous_identity"]:
            lines.append(
                f"- **Ambiguous identity — {subject}:** separate matching records: "
                + (", ".join(map(link, candidates)) or "no current candidates shown")
                + ". Do not equate them."
            )
            for eid in candidates:
                count = connection_counts[eid]
                lines.append(
                    f"  - {link(eid)}: "
                    + (
                        f"{count} declared connection(s) shown below."
                        if count
                        else "no declared connection shown in this bounded read."
                    )
                )
        elif candidates:
            facet = (
                f" (title match using {_literal(group['matched_subject'])}; deadline facet omitted)"
                if group.get("matched_subject")
                else ""
            )
            lines.append(f"- {subject}{facet}: " + ", ".join(map(link, candidates)))
        else:
            lines.append(
                f"- {subject}: no direct title candidate shown; related records may appear below."
            )

    if result["relationships"]:
        lines += ["", "**Declared relationships**"]
        for relation in result["relationships"]:
            source, target = relation["source_id"], relation["target_id"]
            if source not in labels or target not in labels:
                continue
            role = ROLE_LABELS.get(relation["role"])
            if not role:
                role = "declares " + _literal(relation["label"])
            lines.append(f"- {link(source)} — {role} → {link(target)}.")
    else:
        lines += ["", "No current declared relationships shown."]

    if result["tasks"]:
        lines += ["", "**Current commitments**"]
        for task in result["tasks"]:
            eid = task["entry_id"]
            if eid not in labels:
                continue
            details = [
                "status " + _literal(task["domain_status"] or "unmapped"),
                "current deadline " + _literal(task["due_date"] or "not recorded"),
                "dependencies " + _literal(task["dependency_state"]),
                "completion " + _literal(task["completion"]),
            ]
            if task["blocker"]:
                details.append("blocker: " + _literal(task["blocker"]))
            if task["completion_evidence"]:
                evidence = task["completion_evidence"]
                details.append(
                    "supporting evidence: "
                    + _entry_link(evidence["entry_id"], evidence["title"])
                )
            lines.append(f"- {link(eid)}: " + "; ".join(details) + ".")

    lines += ["", "## Historical conversation statements (not current facts)"]
    history: dict[tuple[str, str], dict] = {}
    for group in result["subjects"]:
        for item in group["historical_statements"]:
            if THREAD_PATH.fullmatch(item["href"]):
                key = (
                    (item["href"], item["quote"])
                    if item["excerpt"]
                    else ("full", " ".join(item["quote"].split()))
                )
                prior = history.get(key)
                if prior is None or item["date"] > prior["date"]:
                    history[key] = item
    if not history:
        lines.append("No authorized historical quotation shown.")
    for item in sorted(history.values(), key=lambda x: (x["date"], x["href"])):
        excerpt = " (excerpt)" if item["excerpt"] else ""
        if item.get("match") == "project_qualifier_omitted":
            excerpt += " (related phrase; project qualifier omitted)"
        lines.append(
            f'- [{_literal(item["date"])} conversation]({item["href"]}){excerpt}: “{_literal(item["quote"])}”'
        )

    lines += [
        "",
        "Bounded read (up to two relation hops), not an exhaustive inventory. "
        "Missing links or quotes do not prove absence. Historical statements "
        "may be outdated; current records above establish current mapped facts. "
        "No assignment, execution or change was authorized by this read.",
    ]
    report = "\n".join(lines)
    if len(report.encode("utf-8")) > MAX_REPORT_BYTES:
        return render_relational_report({"coverage": "budget_exceeded"})
    return report
