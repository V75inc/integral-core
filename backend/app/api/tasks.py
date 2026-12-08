"""Native Tasks visibility and explicit record authorship, never execution."""

from fastapi import Request
from jvspatial.api import endpoint
from pydantic import ValidationError

from app.api.errors import BadRequestError, InsufficientPermissionsError
from app.api.utils import is_native_session_request, resolve_principal_id
from app.schemas.tasks import TaskDraft
from app.services.request_scope import resolve_workspace_id_from_request
from app.services.task_capture import (
    apply_task_capture,
    list_task_destinations,
    prepare_task,
)
from app.services.task_visibility import list_declared_tasks


async def _tasks_scope(request: Request) -> tuple[str, str]:
    """Bind the native user and currently admitted explicit workspace."""
    principal = resolve_principal_id(request)
    if not principal or not is_native_session_request(request, principal):
        raise InsufficientPermissionsError(
            message="A native sign-in session is required"
        )
    if not request.headers.get("X-Integral-Scope"):
        raise BadRequestError(message="Select a workspace")
    workspace_id = await resolve_workspace_id_from_request(request, principal)
    return principal, workspace_id or ""


@endpoint("/tasks", methods=["GET"], auth=True, tags=["Tasks"])
async def get_tasks(request: Request, limit: int = 20, cursor: str = "") -> dict:
    """List published task Entries for a signed-in native user in one workspace."""
    principal, workspace_id = await _tasks_scope(request)
    return (
        await list_declared_tasks(
            user_id=principal,
            workspace_id=workspace_id or "",
            limit=limit,
            cursor=cursor or None,
        )
    ).model_dump()


@endpoint("/tasks/destinations", methods=["GET"], auth=True, tags=["Tasks"])
async def get_task_destinations(request: Request) -> dict:
    """List published task types the native caller may author."""
    principal, workspace_id = await _tasks_scope(request)
    return (
        await list_task_destinations(user_id=principal, workspace_id=workspace_id)
    ).model_dump()


@endpoint("/tasks", methods=["POST"], auth=True, tags=["Tasks"])
async def create_task(request: Request) -> dict:
    """Explicit native-user submission of a task record, never an assignment."""
    principal, workspace_id = await _tasks_scope(request)
    try:
        draft = TaskDraft.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise BadRequestError(
            message="Invalid task outcome, destination, date or notes"
        ) from exc
    payload = await prepare_task(
        user_id=principal, workspace_id=workspace_id, draft=draft, native_user=True
    )
    return await apply_task_capture(
        user_id=principal, workspace_id=workspace_id, payload=payload
    )
