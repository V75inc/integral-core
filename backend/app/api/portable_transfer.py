"""Shared App/Track archive transport; all graph work stays in services."""

import json

from fastapi import Request
from fastapi.responses import Response
from jvspatial.api import endpoint
from pydantic import ValidationError

from app.api.errors import BadRequestError, MissingAuthenticationError
from app.api.utils import resolve_principal_id
from app.schemas.portable_transfer import ExportSelection
from app.services.admitted_packages import admitted_package_rows
from app.services.portable_archive import MAX_ARCHIVE_BYTES
from app.services.portable_package_admission import admit_packages_from_archive
from app.services.portable_transfer import (
    export_download,
    import_resources,
    preview_resources,
)
from app.services.request_scope import resolve_workspace_id_from_request


async def _scope(request: Request) -> tuple[str, str]:
    user_id = resolve_principal_id(request)
    if not user_id:
        raise MissingAuthenticationError(message="Authentication required")
    from app.services.permissions import get_user_node

    profile = await get_user_node(user_id)
    if profile is None:
        raise MissingAuthenticationError(message="Authenticated profile is unavailable")
    return profile.id, await resolve_workspace_id_from_request(request, user_id)


async def _archive_body(request: Request) -> bytes:
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_ARCHIVE_BYTES:
            raise BadRequestError(message="Portable archive exceeds 50 MiB")
        chunks.extend(chunk)
    return bytes(chunks)


@endpoint("/portable/export", methods=["POST"], auth=True, tags=["Portability"])
async def export_portable_resources(request: Request) -> Response:
    """Download a selection using the shared permission-scoped archive service."""
    user_id, workspace_id = await _scope(request)
    try:
        body = ExportSelection.model_validate(await request.json())
    except (ValidationError, ValueError) as exc:
        raise BadRequestError(
            message="Select Apps or Tracks and a valid export option"
        ) from exc
    content, omitted = await export_download(
        user_id=user_id, workspace_id=workspace_id, selection=body
    )
    mode = "partial" if omitted else body.mode
    headers = {
        "Content-Disposition": f'attachment; filename="integral-{body.kind}s-{mode}.integral.zip"',
        "Cache-Control": "no-store",
    }
    if body.allow_incomplete:
        # Transport only a bounded sample of already authorized record labels.
        labels = [label[:160] for label in omitted[:48]]
        while len(json.dumps(labels)) > 3500:
            labels.pop()
        headers["X-Integral-Skipped-Entries"] = json.dumps(labels)
        headers["X-Integral-Skipped-Entry-Count"] = str(len(omitted))
    return Response(content=content, media_type="application/zip", headers=headers)


@endpoint("/portable/preview", methods=["POST"], auth=True, tags=["Portability"])
async def preview_portable_resources(request: Request) -> dict:
    """Validate an archive without creating resources."""
    user_id, workspace_id = await _scope(request)
    return await preview_resources(
        user_id=user_id, workspace_id=workspace_id, data=await _archive_body(request)
    )


@endpoint("/portable/import", methods=["POST"], auth=True, tags=["Portability"])
async def import_portable_resources(request: Request) -> dict:
    """Import new private copies in the currently authenticated workspace."""
    user_id, workspace_id = await _scope(request)
    include_data = request.query_params.get("include_data", "true")
    if include_data not in {"true", "false"}:
        raise BadRequestError(message="include_data must be true or false")
    return await import_resources(
        user_id=user_id,
        workspace_id=workspace_id,
        data=await _archive_body(request),
        app_id=request.query_params.get("app_id", ""),
        include_data=include_data == "true",
    )


@endpoint(
    "/portable/admitted-packages", methods=["GET"], auth=True, tags=["Portability"]
)
async def list_admitted_packages(request: Request) -> dict:
    """List admitted packages for the active workspace and their removal blockers."""
    user_id, workspace_id = await _scope(request)
    rows = await admitted_package_rows(user_id=user_id, workspace_id=workspace_id)
    return {"packages": rows, "total": len(rows)}


@endpoint("/portable/admit-packages", methods=["POST"], auth=True, tags=["Portability"])
async def admit_portable_packages(request: Request) -> dict:
    """Admit packages bundled in an archive into this workspace's library."""
    user_id, workspace_id = await _scope(request)
    confirm = request.query_params.get("confirm_executable_code", "").strip().lower()
    if confirm not in {"true", "1", "yes", "on"}:
        raise BadRequestError(
            message="Explicit confirmation is required before admitting package code"
        )
    package_slugs = request.query_params.getlist("package_slug") or None
    return await admit_packages_from_archive(
        user_id=user_id,
        workspace_id=workspace_id,
        data=await _archive_body(request),
        package_slugs=package_slugs,
        confirm_executable_code=True,
    )
