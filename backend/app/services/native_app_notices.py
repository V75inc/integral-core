"""Core-owned, recipient-bound App notices. No generic send route or free-form text."""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from jvspatial.core import Object
from jvspatial.core.context import get_default_context

from app.agentive.services import profile_management, work_items
from app.models.nodes import ChatThread
from app.services import chat_threads, chat_turn_registry
from app.services.app_operations.transaction_scope import (
    current_graph_transaction_database,
)
from app.services.chat_history_authority import chat_history_workspace
from app.services.operational_model_signature import (
    compute_bundle_payload,
    verify_bundle_signature,
)
from app.services.workspace_permissions import can_access_workspace


class AppNotice(Object):
    """Private graph receipt. Transcript and events contain no evidence."""

    message: str
    thread: str
    recipient: str
    workspace: str
    installation: str
    actor: str
    revision: str
    reviewer: str
    epoch: str
    job: str
    claim: str
    proposal: str
    digest: str


@dataclass(frozen=True)
class Authority:
    """Provisioned only by a trusted Core host, never from user input."""

    bundle: Path
    publisher: str
    digest: str
    thread: str
    title: str

    def valid(self, g):
        """Require a positive verified signature even under developer settings."""
        if (
            not self.publisher
            or not self.digest
            or not g.existence_allowed
            or time.time() >= g.expires
        ):
            return False
        try:
            signature = verify_bundle_signature(
                self.bundle, self.publisher, require_signature=True
            )
            if not signature.verified or signature.reason != "valid":
                return False
            if compute_bundle_payload(self.bundle).hex() != self.digest:
                return False
            return (
                json.loads((self.bundle / "notice.json").read_text())
                == {
                    "operation": "deliver_proposal_notice_v1",
                    "workspace": g.workspace,
                    "app": g.app,
                    "slug": g.slug,
                    "profile": "staff",
                    "principal": g.actor,
                    "version": g.profile_version,
                    "recipient": g.principal,
                    "purpose": g.purpose,
                    "source_tracks": (
                        [src.track for src in g.inputs]
                        if getattr(g, "inputs", ())
                        else [g.needs, g.offers]
                    ),
                    "objective": g.objective,
                    "objective_revision": g.objective_revision,
                    "retain_existence": True,
                    "thread": self.thread,
                    "title": self.title,
                    "expires": g.expires,
                }
                and compute_bundle_payload(self.bundle).hex() == self.digest
            )
        except (ValueError, OSError):
            return False


_hosts = {}


def attach(workspace, app, host):
    """One admitted implementation per installation."""
    key = (workspace, app)
    if key in _hosts:
        raise ValueError("Already admitted")
    _hosts[key] = host


def detach(workspace, app):
    """A missing installation cannot deliver or resolve notices."""
    _hosts.pop((workspace, app), None)


async def destination(g, *, writing=False):
    """Exclude archived, foreign, misbound, ambiguous or busy destinations."""
    permit = g.notice
    if not permit or not permit.valid(g) or g.recipient != g.principal:
        return None
    if await can_access_workspace(g.recipient, g.workspace) not in (
        "member",
        "owner",
        "admin",
    ):
        return None
    cfg = await profile_management.record(g.workspace)
    profile = cfg.profiles.get("staff", {}) if cfg else {}
    principal = (
        await profile_management.current_principal(cfg, "staff", profile)
        if profile
        else None
    )
    published = profile.get("published") or {}
    if (
        not principal
        or principal.id != g.actor
        or str(published.get("version")) != g.profile_version
        or not published.get("name")
    ):
        return None
    if await chat_history_workspace(g.recipient, permit.thread) != g.workspace:
        return None
    await get_default_context()._evict_from_cache(permit.thread)
    t = await ChatThread.get(permit.thread)
    if (
        not t
        or t.archived
        or t.workspace_id != g.workspace
        or t.user_id != g.recipient
        or t.agent_profile_key != "staff"
        or t.provider_id != "integral_native"
        or t.title != permit.title
    ):
        return None
    if writing and (t.active_work_item_id or chat_turn_registry.get_turn(t.id)):
        return None
    return t, published["name"]


async def deliver(g, item, claim, proposal):
    """Only within an admitted, leased App job. Failure rolls back the claim."""
    tx = current_graph_transaction_database()
    host = _hosts.get((g.workspace, g.app))
    if (
        not tx
        or not host
        or host.bound != g
        or not g.policy.chat
        or g.destination != "native_chat"
        or not g.notice
    ):
        raise PermissionError("No App authority")
    current = await work_items._current_work_item(item.work_item_id)
    if (
        not current
        or current.origin != "app_schedule"
        or current.workspace_id != g.workspace
        or current.app_id != g.app
        or current.principal_id != g.principal
        or current.status != "running"
        or (current.lease_token, current.lease_fence)
        != (item.lease_token, item.lease_fence)
    ):
        raise PermissionError("No active work")
    if not await tx.lock_record("node", g.notice.thread):
        raise PermissionError("Destination unavailable")
    admitted = await destination(g, writing=True)
    if not admitted or not await host.review(g, proposal.id):
        raise PermissionError("Release withheld")
    t, _ = admitted
    mid = "n.ChatMessage." + uuid4().hex
    notice, created = await AppNotice.create_if_absent(
        id="o.AppNotice." + mid.rsplit(".", 1)[-1],
        message=mid,
        thread=t.id,
        recipient=g.recipient,
        workspace=g.workspace,
        installation=g.app,
        actor=g.actor,
        revision=g.profile_version,
        reviewer=g.principal,
        epoch=g.epoch,
        job=item.work_item_id,
        claim=claim,
        proposal=proposal.id,
        digest=g.notice.digest,
    )
    if not created:
        raise PermissionError("Duplicate message")
    await chat_threads.append_message(thread=t, role="app", parts=[], message_id=mid)
    if not g.notice.valid(g) or notice.actor != g.actor:
        raise PermissionError("Delivery expired")
    return mid


async def author(thread, mid):
    """Refuse role-only writes. The receipt precedes native append inside the same transaction."""
    if not mid or not current_graph_transaction_database():
        raise PermissionError("Missing notice receipt")
    notice = await AppNotice.get("o.AppNotice." + mid.rsplit(".", 1)[-1])
    if (
        not notice
        or notice.message != mid
        or (notice.thread, notice.workspace, notice.recipient)
        != (thread.id, thread.workspace_id, thread.user_id)
    ):
        raise PermissionError("Unknown sender")
    return notice.actor


async def _admit_notice(user, ws, tid, mid):
    """Recheck the current installation, owner, destination and message parent."""
    if (
        not mid.startswith("n.ChatMessage.")
        or len(mid) != len("n.ChatMessage.") + 32
        or mid.count(".") != 2
    ):
        return None
    receipt = await AppNotice.get("o.AppNotice." + mid.rsplit(".", 1)[-1])
    if (
        not receipt
        or receipt.message != mid
        or (receipt.recipient, receipt.workspace, receipt.thread) != (user, ws, tid)
    ):
        return None
    host = _hosts.get((ws, receipt.installation))
    g = host.bound if host else None
    if (
        not g
        or not g.notice
        or not g.policy.chat
        or g.destination != "native_chat"
        or g.notice.thread != tid
        or g.notice.digest != receipt.digest
        or g.epoch != receipt.epoch
        or g.actor != receipt.actor
        or g.recipient != user
        or g.profile_version != receipt.revision
    ):
        return None
    admitted = await destination(g)
    if not admitted:
        return None
    db = get_default_context().database
    parents = await db.find("edge", {"target": mid, "entity": "CONTAINS"}, limit=2)
    if len(parents) != 1 or parents[0].get("source") != tid:
        return None
    return host, g, receipt, admitted[1]


async def conversation_for(g, user, mid, proposal_id):
    """Only link the recipient's already delivered notice for this live evidence."""
    if user != g.recipient or not g.notice or not mid:
        return None
    authorized = await _admit_notice(user, g.workspace, g.notice.thread, mid)
    if not authorized:
        return None
    _, current, receipt, _ = authorized
    if current != g or receipt.proposal != proposal_id:
        return None
    return receipt.thread


async def resolve(user, ws, tid, mid):
    """Resolve one current generation. A message ID never confers authority."""
    authorized = await _admit_notice(user, ws, tid, mid)
    if not authorized:
        return None
    host, g, receipt, sender = authorized
    proposal = await host.review(g, receipt.proposal)
    if not proposal:
        return None
    result = {"sender": sender, "reason": proposal["why"], "link": proposal["offer"]}
    if g.discovery:
        result.update(
            linkLabel="Review connected entry",
            sourceLink=proposal["request"],
            uncertainty=proposal["uncertainty"],
            nextDecision=proposal["nextDecision"],
        )
    elif g.relation:
        result["linkLabel"] = "Review " + g.spec.right.label.lower()
    if g.linked_requests and proposal.get("progress"):
        result.update(
            workspace=g.workspace,
            progress=proposal["progress"],
            resource=proposal["resource"],
            available=proposal["available"],
        )
    return result
