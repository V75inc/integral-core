"""Durable scalar-keyed Web Chat receipts (I-GRAPH-02)."""

from jvspatial.core import Object

from app.models.indexing import attribute


class WebChatTurnReceipt(Object):
    """A private turn reservation and its optional, write-once encrypted reply."""

    request_ciphertext: str = ""
    fence_digest: str = ""
    reply_ciphertext: str = ""
    history_scope_digest: str = ""
    history_event_ciphertext: str = ""
    history_completed_at: str = ""
    # Written once with the reply by the fence CAS; no customer identity or text.
    analytics_workspace_id: str = ""
    analytics_profile_key: str = ""
    analytics_server_ms: int | None = None
    analytics_runtime_ms: int | None = None
    analytics_bucket: str = attribute(default="", indexed=True)
    analytics_user_key: str = ""
    analytics_interaction_key: str = ""
