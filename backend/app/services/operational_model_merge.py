"""Merge library manifests or track templates into attached OperationalModels."""

from __future__ import annotations

import asyncio
import copy
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, List, Optional, Protocol

from jvspatial.api.exceptions import ResourceNotFoundError

from app.exceptions import BadRequestError, CustomSkillPublicCatalogRejectedError
from app.models.edges import (
    CATALOGS,
    CONTAINS,
    DEFINES_TRACK_PROFILE,
    HAS_OPERATIONAL_MODEL,
    OWNS,
)
from app.models.nodes import (
    App,
    EntryType,
    OperationalModel,
    Tag,
    Track,
    View,
)
from app.services.app_graph import (
    catalog_track,
    catalog_view_under_track,
    create_track_view,
    ensure_catalog_edge,
    get_app_attached_operational_model,
    get_or_create_views_registry_for_operational_model,
    get_track_attached_operational_model,
)
from app.services.library_package_visibility import (
    assert_library_package_installable_in_workspace,
)
from app.services.operational_model_compile import (
    default_tab_order_for,
    keep_person_tab_order,
)
from app.services.operational_model_runtime import (
    SCHEMA_VERSION,
    app_manifest_provisioning_enabled,
    compile_canonical_manifest,
    materialize_view_config_from_spec,
    normalize_entry_type_form_schema,
    normalize_view_config,
    seed_taxonomy_for_track,
    slug_manifest_key,
    synchronize_track_view_default_flags,
)
from app.services.permissions import get_user_node

if TYPE_CHECKING:
    from app.services.installed_materialization_origin import MaterializedTrack

logger = logging.getLogger(__name__)


def _view_materialization_identity(*, name: str, view_type: str, track_id: str) -> str:
    """Return the stable identity used to adopt pre-manifest scaffold views."""
    return "::".join(
        (
            str(view_type or "").strip().lower(),
            slug_manifest_key(str(name or "")),
            str(track_id or "").strip(),
        )
    )


def _merge_v2_keyed_list(
    target: List[Dict[str, Any]],
    incoming: List[Dict[str, Any]],
    *,
    key_field: str = "key",
) -> List[Dict[str, Any]]:
    """Merge two v2 keyed-list sections with key-based dedup; incoming wins.

    Phase 10 Plan 10-03 — used for skills/agents/seeds/requires_apps merge.
    Preserves target-only entries, replaces collisions with incoming spec,
    appends incoming-only entries in source order.
    """
    by_key: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for spec in list(target or []) + list(incoming or []):
        if not isinstance(spec, dict):
            continue
        k = str(spec.get(key_field) or "")
        if not k:
            continue
        if k not in by_key:
            order.append(k)
        by_key[k] = spec
    return [by_key[k] for k in order]


def _form_schema_from_entry_type_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Merge manifest ``form_schema`` with top-level ``fields`` / ``base_fields`` / ``required_tag_groups``."""
    raw_fs = spec.get("form_schema")
    if isinstance(raw_fs, dict) and raw_fs:
        merged = dict(raw_fs)
        if "fields" not in merged and spec.get("fields") is not None:
            merged["fields"] = list(spec.get("fields") or [])
        if "base_fields" not in merged and spec.get("base_fields") is not None:
            merged["base_fields"] = spec.get("base_fields")
        if (
            "required_tag_groups" not in merged
            and spec.get("required_tag_groups") is not None
        ):
            merged["required_tag_groups"] = list(spec.get("required_tag_groups") or [])
        if "related_views" not in merged and spec.get("related_views") is not None:
            merged["related_views"] = list(spec.get("related_views") or [])
        # Prefer non-empty top-level chrome over an empty nested form_schema
        # list (normalize often materializes ``ui_contributions: []``).
        top_ui = spec.get("ui_contributions")
        if isinstance(top_ui, list) and top_ui:
            cur_ui = merged.get("ui_contributions")
            if not (isinstance(cur_ui, list) and cur_ui):
                merged["ui_contributions"] = list(top_ui)
        elif (
            "ui_contributions" not in merged
            and spec.get("ui_contributions") is not None
        ):
            merged["ui_contributions"] = list(spec.get("ui_contributions") or [])
        if "open_as_page" not in merged and spec.get("open_as_page") is not None:
            merged["open_as_page"] = bool(spec.get("open_as_page"))
        if "canvas" not in merged and spec.get("canvas") is not None:
            merged["canvas"] = spec.get("canvas")
        if "confirmation" not in merged and "confirmation" in spec:
            merged["confirmation"] = spec["confirmation"]
        if "create_wizard" not in merged and spec.get("create_wizard") is not None:
            merged["create_wizard"] = spec.get("create_wizard")
        if "singleton" not in merged and spec.get("singleton") is not None:
            merged["singleton"] = bool(spec.get("singleton"))
        for key in ("search_index", "task_semantics", "goal_semantics"):
            if key in spec:
                merged[key] = spec[key]
        if spec.get("key") and "_manifest_entry_type_key" not in merged:
            merged["_manifest_entry_type_key"] = str(spec.get("key") or "")
        return normalize_entry_type_form_schema(merged)
    out: Dict[str, Any] = {"fields": list(spec.get("fields") or [])}
    for key in ("search_index", "task_semantics", "goal_semantics"):
        if key in spec:
            out[key] = spec[key]
    if spec.get("key"):
        out["_manifest_entry_type_key"] = str(spec.get("key") or "")
    if spec.get("base_fields") is not None:
        out["base_fields"] = spec.get("base_fields")
    if spec.get("required_tag_groups") is not None:
        out["required_tag_groups"] = list(spec.get("required_tag_groups") or [])
    if spec.get("related_views") is not None:
        out["related_views"] = list(spec.get("related_views") or [])
    if spec.get("ui_contributions") is not None:
        out["ui_contributions"] = list(spec.get("ui_contributions") or [])
    if spec.get("open_as_page") is not None:
        out["open_as_page"] = bool(spec.get("open_as_page"))
    if spec.get("canvas") is not None:
        out["canvas"] = spec.get("canvas")
    if "confirmation" in spec:
        out["confirmation"] = spec["confirmation"]
    if spec.get("create_wizard") is not None:
        out["create_wizard"] = spec.get("create_wizard")
    # One-record types (``singleton``): the compiler sets it, and create-time
    # enforcement reads it from the stored form_schema, so it must be carried.
    if spec.get("singleton") is not None:
        out["singleton"] = bool(spec.get("singleton"))
    return normalize_entry_type_form_schema(out)


def merge_entry_type_schema_from_spec(
    cur_norm: Dict[str, Any],
    desired_schema: Dict[str, Any],
    *,
    spec_key: str = "",
) -> tuple[Dict[str, Any], bool]:
    """Merge manifest entry-type fields into an existing normalized form_schema.

    Backfills ``_manifest_entry_type_key``, ``base_fields``, and any missing
    custom fields (by ``key``), and advances ``open_as_page``, ``canvas`` and
    ``related_views`` when the manifest declares them. Existing fields with the same key are shallow-
    merged so enum/column metadata can advance on library update.
    """
    changed = False
    out = dict(cur_norm)
    if spec_key and not out.get("_manifest_entry_type_key"):
        out["_manifest_entry_type_key"] = spec_key
        changed = True
    des_bf = desired_schema.get("base_fields") or {}
    cur_bf = out.get("base_fields") or {}
    if desired_schema.get("base_fields") is not None and cur_bf != des_bf:
        out["base_fields"] = des_bf
        changed = True
    # Page-level behaviour the manifest owns and a library update must carry:
    # whether the entry opens as a page, its file canvas, and the views mounted
    # on it (e.g. an action bar). Only keys the manifest declares are advanced.
    for page_key in ("open_as_page", "canvas", "related_views"):
        if page_key in desired_schema and desired_schema[page_key] is not None:
            if out.get(page_key) != desired_schema[page_key]:
                out[page_key] = desired_schema[page_key]
                changed = True
    cur_fields = [f for f in list(out.get("fields") or []) if isinstance(f, dict)]
    des_fields = [
        f for f in list(desired_schema.get("fields") or []) if isinstance(f, dict)
    ]
    by_key: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for f in cur_fields:
        fk = str(f.get("key") or "").strip()
        if not fk or fk in by_key:
            continue
        by_key[fk] = dict(f)
        order.append(fk)
    for df in des_fields:
        dk = str(df.get("key") or "").strip()
        if not dk:
            continue
        if dk not in by_key:
            by_key[dk] = dict(df)
            order.append(dk)
            changed = True
            continue
        merged = {**by_key[dk], **df}
        if merged != by_key[dk]:
            by_key[dk] = merged
            changed = True
    if changed:
        out["fields"] = [by_key[k] for k in order if k in by_key]
    # Library UI chrome (document shells, owns_form) must advance on merge —
    # otherwise stale extension_view contribs block the region-system shell.
    # Never clobber non-empty chrome with an empty desired list: attached
    # manifests / normalize often omit contribs and compile them to ``[]``,
    # which previously wiped owns_form shells back to the flat field form.
    _list_chrome = ("ui_contributions", "related_views", "required_tag_groups")
    for key in (
        "ui_contributions",
        "related_views",
        "required_tag_groups",
        "open_as_page",
        "create_wizard",
        "confirmation",
        "singleton",
    ):
        if key not in desired_schema:
            continue
        des_val = desired_schema.get(key)
        cur_val = out.get(key)
        if key in _list_chrome:
            des_empty = des_val is None or des_val == []
            cur_nonempty = isinstance(cur_val, list) and len(cur_val) > 0
            if des_empty and cur_nonempty:
                continue
        if cur_val != des_val:
            out[key] = des_val
            changed = True
    return normalize_entry_type_form_schema(out), changed


class _LibraryManifestSource(Protocol):
    """Anything that exposes ``manifest`` for merge (OperationalModel or in-memory shim)."""

    manifest: Dict[str, Any]


def _merge_package_meta(
    target_pkg: Dict[str, Any], incoming_pkg: Dict[str, Any]
) -> Dict[str, Any]:
    merged = {**target_pkg, **incoming_pkg}
    tgt_deps = list(target_pkg.get("dependencies") or [])
    inc_deps = list(incoming_pkg.get("dependencies") or [])
    dep_by_id: Dict[str, Dict[str, Any]] = {}
    for dep in tgt_deps + inc_deps:
        if not isinstance(dep, dict):
            continue
        dep_id = str(dep.get("id") or "")
        if dep_id:
            dep_by_id[dep_id] = dep
    merged["dependencies"] = list(dep_by_id.values())
    tgt_caps = list(target_pkg.get("capabilities") or [])
    inc_caps = list(incoming_pkg.get("capabilities") or [])
    cap_by_type: Dict[str, Dict[str, Any]] = {}
    for cap in tgt_caps + inc_caps:
        if isinstance(cap, str):
            ctype = cap
            cap = {"type": ctype, "config": {}}
        if not isinstance(cap, dict):
            continue
        ctype = str(cap.get("type") or "")
        if ctype:
            cap_by_type[ctype] = cap
    merged["capabilities"] = list(cap_by_type.values())
    return merged


def _append_applied_migrations(
    target_manifest: Dict[str, Any],
    *,
    canonical: Dict[str, Any],
    source_id: str,
) -> Dict[str, Any]:
    out = copy.deepcopy(target_manifest)
    existing = list(out.get("applied_migrations") or [])
    seen = {
        f"{str(m.get('source_id') or '')}:{str(m.get('from_version') or '')}:{str(m.get('to_version') or '')}"
        for m in existing
        if isinstance(m, dict)
    }
    now = datetime.now(timezone.utc).isoformat()
    for mig in list(canonical.get("migrations") or []):
        if not isinstance(mig, dict):
            continue
        key = f"{source_id}:{str(mig.get('from_version') or '')}:{str(mig.get('to_version') or '')}"
        if key in seen:
            continue
        seen.add(key)
        existing.append(
            {
                "source_id": source_id,
                "from_version": str(mig.get("from_version") or ""),
                "to_version": str(mig.get("to_version") or ""),
                "applied_at": now,
            }
        )
    out["applied_migrations"] = existing
    return out


def _merge_track_taxonomy(
    target_taxonomy: Dict[str, Any], incoming_taxonomy: Dict[str, Any]
) -> Dict[str, Any]:
    groups: Dict[str, Dict[str, Any]] = {}
    for raw_group in list(target_taxonomy.get("tag_groups") or []) + list(
        incoming_taxonomy.get("tag_groups") or []
    ):
        if not isinstance(raw_group, dict):
            continue
        gkey = str(raw_group.get("key") or "")
        if not gkey:
            continue
        current = groups.get(gkey, {"key": gkey, "name": raw_group.get("name") or gkey})
        tag_by_key: Dict[str, Dict[str, Any]] = {
            str(t.get("key") or ""): t
            for t in list(current.get("tags") or [])
            if isinstance(t, dict) and str(t.get("key") or "")
        }
        for tag in list(raw_group.get("tags") or []):
            if not isinstance(tag, dict):
                continue
            tkey = str(tag.get("key") or "")
            if not tkey:
                continue
            tag_by_key[tkey] = tag
        current["tags"] = list(tag_by_key.values())
        groups[gkey] = current
    return {"tag_groups": list(groups.values())}


def _merge_track_tier_into_manifest(
    target_manifest: Dict[str, Any], canonical: Dict[str, Any], tier: Dict[str, Any]
) -> Dict[str, Any]:
    target = compile_canonical_manifest(manifest=target_manifest or {})
    target_tier = target.get("track") or {}
    from app.services.operational_model_runtime import _slug

    # The incoming tier's suppress_feed_fallback intent is authoritative —
    # computed up front so the view union below can honor it, not just the
    # final re-compile (see the field below: suppress:true alone doesn't
    # strip an ALREADY-unioned "feed" view, it only skips adding a new one).
    incoming_suppresses_feed = bool(
        tier.get(
            "suppress_feed_fallback", target_tier.get("suppress_feed_fallback", False)
        )
    )

    entry_by_key: Dict[str, Dict[str, Any]] = {}
    for spec in list(target_tier.get("entry_types") or []) + list(
        tier.get("entry_types") or []
    ):
        if not isinstance(spec, dict):
            continue
        key = _slug(str(spec.get("key") or spec.get("name") or ""))
        if key:
            entry_by_key[key] = spec
    target_views = list(target_tier.get("views") or [])
    target_defaults = dict(target_tier.get("defaults") or {})
    if incoming_suppresses_feed:
        # target_tier came from compiling target_manifest fresh (line above)
        # — if that raw manifest itself never declared suppress_feed_fallback
        # (e.g. it predates this fix, or is a generic non-templated
        # bootstrap), compiling it just invented a default Feed view (and
        # pointed defaults.default_view at it) that has no business
        # surviving into a merge whose incoming tier explicitly doesn't
        # want one — dropping the view without also dropping the now-
        # dangling default_view reference would just trade one validation
        # failure for another.
        target_views = [
            v
            for v in target_views
            if str((v or {}).get("view_type") or "").strip().lower() != "feed"
        ]
        if str(target_defaults.get("default_view") or "") == "feed":
            target_defaults.pop("default_view", None)
    view_by_key: Dict[str, Dict[str, Any]] = {}
    for spec in target_views + list(tier.get("views") or []):
        if not isinstance(spec, dict):
            continue
        key = str(spec.get("key") or spec.get("name") or "")
        if key:
            view_by_key[key] = spec
    merged = {
        "operational_model_schema_version": SCHEMA_VERSION,
        "scope": "track",
        "track": {
            "entry_types": list(entry_by_key.values()),
            "views": list(view_by_key.values()),
            "taxonomy": _merge_track_taxonomy(
                target_tier.get("taxonomy") or {}, tier.get("taxonomy") or {}
            ),
            "defaults": {
                **target_defaults,
                **(tier.get("defaults") or {}),
            },
            # The incoming tier's own declared intent wins — a manifest
            # update turning suppression on/off must take effect even if
            # the target's prior compiled state disagreed. Falls back to
            # the target's existing value only when the incoming tier is
            # silent on it (e.g. a merge call that never compiled it, as
            # opposed to one that just doesn't want it suppressed).
            "suppress_feed_fallback": incoming_suppresses_feed,
        },
        "package": _merge_package_meta(
            target.get("package") or {}, canonical.get("package") or {}
        ),
        "migrations": list(target.get("migrations") or [])
        + list(canonical.get("migrations") or []),
    }
    out = compile_canonical_manifest(manifest=merged)
    # compile_canonical_manifest drops non-schema keys. Preserve the
    # space_track_template discriminator so by-reference anchor reuse
    # (_resolve_or_create_template_operational_model) keeps matching.
    prior_mat = (
        target_manifest.get("materialization")
        if isinstance(target_manifest, dict)
        else None
    )
    if isinstance(prior_mat, dict) and prior_mat:
        out["materialization"] = dict(prior_mat)
    return out


async def _resolve_library_dependency_chain(
    library_cp: OperationalModel,
    *,
    workspace_id: str = "",
    user_id: Optional[str] = None,
) -> List[OperationalModel]:
    from app.services.library_dependencies import admitted_library_dependency_chain

    return await admitted_library_dependency_chain(
        library_cp.id, workspace_id, user_id=user_id
    )


async def verify_track_template_in_app(
    app_id: str, template_id: str
) -> OperationalModel:
    """Ensure ``template_id`` is a DEFINES_TRACK_PROFILE child of the App attached CP."""
    sp = await App.get(app_id)
    if not sp:
        raise ResourceNotFoundError(message="App not found")
    sacp = await get_app_attached_operational_model(sp)
    if not sacp:
        raise BadRequestError(message="App has no attached operational model")
    templates = await sacp.nodes(
        edge=[DEFINES_TRACK_PROFILE], node=["OperationalModel"]
    )
    ids = {t.id for t in templates}
    if template_id not in ids:
        raise BadRequestError(
            message="Template is not defined for this app_node",
        )
    t = await OperationalModel.get(template_id)
    if not t:
        raise ResourceNotFoundError(message="Template not found")
    return t


async def assert_track_template_deletable(template: OperationalModel) -> None:
    """Do not remove schema still used by reference or declared by an App."""
    if await template.count_nodes(
        edge=[HAS_OPERATIONAL_MODEL], node=[Track], direction="in"
    ):
        raise BadRequestError(
            message="This template is used by existing Tracks and cannot be deleted"
        )
    materialization = (template.manifest or {}).get("materialization") or {}
    if materialization.get("kind") == "space_track_template":
        raise BadRequestError(
            message="This template belongs to the App's declared model. Remove its references through a reviewed model revision first"
        )


async def merge_template_operational_model_into_track(
    template_cp: OperationalModel,
    track: Track,
) -> None:
    """Clone CONTAINS EntryType/Tag and cataloged Views from template onto track CP."""
    tcp = await get_track_attached_operational_model(track)
    if not tcp:
        raise BadRequestError(message="Track has no attached operational model")
    now = datetime.now(timezone.utc).isoformat()

    for et in await template_cp.nodes(edge=[CONTAINS], node=["EntryType"]):
        new_et = await EntryType.create(
            name=et.name,
            icon=getattr(et, "icon", None) or "document",
            form_schema=copy.deepcopy(et.form_schema) if et.form_schema else {},
            track_id=track.id,
            is_template=False,
            created_at=now,
            updated_at=now,
        )
        await tcp.connect(new_et, edge=CONTAINS, added_at=now)

    for tag in await template_cp.nodes(edge=[CONTAINS], node=["Tag"]):
        new_tag = await Tag.create(
            name=tag.name,
            color=getattr(tag, "color", None) or "#6B7280",
            track_id=track.id,
            group_key=getattr(tag, "group_key", None),
            aliases=list(getattr(tag, "aliases", None) or []),
            parent_tag_id=getattr(tag, "parent_tag_id", None),
            applies_to_entry_types=list(
                getattr(tag, "applies_to_entry_types", None) or []
            ),
            is_template=False,
            created_at=now,
        )
        await tcp.connect(new_tag, edge=CONTAINS, added_at=now)

    tvreg = await get_or_create_views_registry_for_operational_model(
        template_cp, track=None
    )
    for v in await tvreg.nodes(edge=[CATALOGS], node=["View"]):
        new_v = await create_track_view(
            track,
            name=v.name,
            type=getattr(v, "type", None) or "feed",
            config=normalize_view_config(
                getattr(v, "type", None) or "feed",
                copy.deepcopy(v.config) if v.config else {},
            ),
            track_id=track.id,
            operational_model_id=tcp.id,
            entry_type_keys=list(getattr(v, "entry_type_keys", None) or []),
            default_entry_type_key=str(getattr(v, "default_entry_type_key", "") or ""),
            is_template=False,
            is_default=bool(getattr(v, "is_default", False)),
            hidden=bool(getattr(v, "hidden", False)),
            created_by=getattr(v, "created_by", None) or (track.owner_id or ""),
            created_at=now,
            updated_at=now,
        )
        await catalog_view_under_track(track, new_v)

    canon = await asyncio.to_thread(
        compile_canonical_manifest, manifest=dict(template_cp.manifest or {})
    )
    if canon.get("scope") == "track":
        tier = canon.get("track") or {}
        tcp.manifest = _merge_track_tier_into_manifest(tcp.manifest or {}, canon, tier)
        tcp.updated_at = now
        await tcp.save()

    await synchronize_track_view_default_flags(track)


def _tier_dict(
    manifest: Dict[str, Any], *, for_space: bool, track_type_key: Optional[str] = None
) -> Dict[str, Any]:
    canonical = compile_canonical_manifest(manifest=manifest)
    scope = canonical.get("scope")
    if scope == "track":
        return canonical.get("track") or {}
    if scope == "app":
        app_node = canonical.get("app") or {}
        tracks = list(app_node.get("tracks") or [])
        if not tracks:
            return {}
        if track_type_key:
            for track_spec in tracks:
                if str(track_spec.get("key") or "") == track_type_key:
                    return track_spec
        return tracks[0]
    return {}


async def materialize_app_relations(
    app_cp: OperationalModel,
    canonical: Dict[str, Any],
) -> None:
    """Materialize REFERENCES edges for App-level relations.

    For each relation declared in ``app.relations[]``, resolve the source
    and target track types to actual Tracks within the app_node, then inject a
    ``relation`` field into the matching source EntryType form schemas.
    """
    app_spec = canonical.get("app") or {}
    relations: List[Dict[str, Any]] = list(app_spec.get("relations") or [])
    if not relations:
        return

    # Resolve the owning App from the attached operational model
    app_id = getattr(app_cp, "app_id", None) or ""
    if not app_id:
        return
    app_node = await App.get(app_id)
    if not app_node:
        return

    # Collect all tracks within the app_node, keyed by template_id for lookup
    space_tracks: List[Track] = await app_node.nodes(edge=["CONTAINS"], node=["Track"])
    tracks_by_type_key: Dict[str, Track] = {}
    for t in space_tracks:
        tmpl = str(getattr(t, "template_id", "") or "").strip()
        if tmpl:
            tracks_by_type_key[slug_manifest_key(tmpl)] = t

    now = datetime.now(timezone.utc).isoformat()

    for rel in relations:
        source_key = str(rel.get("source_track_type") or "").strip()
        target_key = str(rel.get("target_track_type") or "").strip()
        rel_key = str(rel.get("key") or "").strip()
        if not source_key or not target_key:
            continue

        source_track = tracks_by_type_key.get(slug_manifest_key(source_key))
        target_track = tracks_by_type_key.get(slug_manifest_key(target_key))
        if not source_track or not target_track:
            continue

        # Get the track-attached operational models and their EntryTypes
        source_tcp = await get_track_attached_operational_model(source_track)
        target_tcp = await get_track_attached_operational_model(target_track)
        if not source_tcp or not target_tcp:
            continue

        target_entry_types: List[EntryType] = await target_tcp.nodes(
            edge=[CONTAINS], node=["EntryType"]
        )
        # Build list of target entry type keys/names for the relation field
        target_et_keys: List[str] = []
        for tet in target_entry_types:
            et_key = slug_manifest_key(str(getattr(tet, "name", "") or ""))
            if et_key:
                target_et_keys.append(et_key)

        source_entry_types: List[EntryType] = await source_tcp.nodes(
            edge=[CONTAINS], node=["EntryType"]
        )
        # Prefer source_field (the EntryType field key apps declare inline) over
        # the relation declaration key — same contract as
        # ``_materialize_cross_app_relations`` (``source.field``). Using
        # ``rel.key`` (e.g. invoice_customer) injected a duplicate field that
        # form_schema exposed but runtime-tier validation rejected.
        source_field = str(rel.get("source_field") or "").strip()
        field_key = (
            source_field
            or rel_key
            or slug_manifest_key(f"rel_{source_key}_to_{target_key}")
        )
        field_name = str(rel.get("name") or field_key)
        source_et_filter = slug_manifest_key(
            str(rel.get("source_entry_type") or "").strip()
        )

        for src_et in source_entry_types:
            if source_et_filter:
                et_key = slug_manifest_key(str(getattr(src_et, "name", "") or ""))
                manifest_key = ""
                schema_probe = src_et.form_schema or {}
                if isinstance(schema_probe, dict):
                    manifest_key = slug_manifest_key(
                        str(schema_probe.get("_manifest_entry_type_key") or "")
                    )
                if et_key != source_et_filter and manifest_key != source_et_filter:
                    continue

            schema = src_et.form_schema or {}
            fields = list(schema.get("fields") or [])
            # Drop stale duplicates previously injected under the relation
            # declaration key when source_field is the canonical field key.
            if source_field and rel_key and rel_key != source_field:
                fields = [
                    f
                    for f in fields
                    if not (
                        isinstance(f, dict)
                        and str(f.get("key") or "") == rel_key
                        and str(f.get("type") or "") == "relation"
                    )
                ]
            # Skip if a relation field for this key already exists
            if any(
                str(f.get("key") or "") == field_key
                and str(f.get("type") or "") == "relation"
                for f in fields
                if isinstance(f, dict)
            ):
                # Still persist cleanup of stale rel_key duplicates.
                if fields != list(schema.get("fields") or []):
                    schema["fields"] = fields
                    src_et.form_schema = normalize_entry_type_form_schema(schema)
                    src_et.updated_at = now
                    await src_et.save()
                continue

            relation_field: Dict[str, Any] = {
                "key": field_key,
                "name": field_name,
                "type": "relation",
                "required": False,
                "readonly": False,
                "default": None,
                "enum": [],
                "relation": {
                    "target_entry_types": target_et_keys,
                    "target_track_types": [slug_manifest_key(target_key)],
                    "allow_cross_track": True,
                    "many": bool(rel.get("many", False)),
                    "inverse_field": rel.get("inverse_field"),
                },
            }
            fields.append(relation_field)
            schema["fields"] = fields
            src_et.form_schema = normalize_entry_type_form_schema(schema)
            src_et.updated_at = now
            await src_et.save()


async def merge_library_manifest_into_operational_model(
    library_cp: _LibraryManifestSource,
    target_cp: OperationalModel,
    track: Optional[Track],
    *,
    for_space: bool = False,
    _skip_dependencies: bool = False,
    _dry_run: bool = False,
    _scope_target: Optional[OperationalModel] = None,
    user_id: Optional[str] = None,
    _materialize_shared_track_only: bool = False,
    _created_entry_type_ids: list[tuple[str, str]] | None = None,
) -> None:
    """Apply ``library_cp.manifest`` tier into ``target_cp`` (never mutates library)."""
    local_default_id = None
    if _materialize_shared_track_only:
        from app.services.operational_model_graph import is_shared_track_profile
        from app.services.view_scope import list_scoped_track_views

        if (
            track is None
            or for_space
            or not isinstance(library_cp, _InMemoryLibraryManifest)
            or not await is_shared_track_profile(target_cp)
            or str(track.attached_operational_model_id) != str(target_cp.id)
        ):
            raise ValueError(
                "Shared track materialization requires its attached template"
            )
        selected = [
            v
            for v in await list_scoped_track_views(track.id)
            if v.is_default and not v.hidden
        ]
        if len(selected) == 1:
            local_default_id = selected[0].id
    if isinstance(library_cp, OperationalModel):
        from app.api.errors import InsufficientPermissionsError
        from app.schemas.policy import Resource
        from app.services.model_authority import (
            model_action_authorized,
            resolve_model_authority,
        )
        from app.services.resource_location import MANAGEMENT_APP_STATES

        scope_target = _scope_target if _scope_target is not None else target_cp
        authority = (
            await resolve_model_authority(
                scope_target.id, allowed_app_states=MANAGEMENT_APP_STATES
            )
            if isinstance(scope_target, OperationalModel)
            else None
        )
        if authority is None and not _dry_run:
            raise ResourceNotFoundError(message="Target operational model not found")
        target_workspace_id = authority.workspace_id if authority is not None else ""
        if (
            user_id
            and authority is not None
            and not await model_action_authorized(
                user_id,
                "operational_model.merge_library",
                Resource(
                    kind="operational_model",
                    id=scope_target.id,
                    scope=f"operational_model:{scope_target.id}",
                ),
            )
        ):
            raise InsufficientPermissionsError(message="Access denied")
        if track is not None and (
            authority is None or ("track", track.id) not in authority.owners
        ):
            raise ResourceNotFoundError(message="Target operational model not found")
        chain = (
            [
                await assert_library_package_installable_in_workspace(
                    library_cp, target_workspace_id, user_id=user_id
                )
            ]
            if _skip_dependencies
            else await _resolve_library_dependency_chain(
                library_cp, workspace_id=target_workspace_id, user_id=user_id
            )
        )
        library_cp = chain[-1]
        # Every dependency was admitted before the first merge write.
        for dep in chain[:-1]:
            await merge_library_manifest_into_operational_model(
                dep,
                target_cp,
                track,
                for_space=for_space,
                _skip_dependencies=True,
                _dry_run=_dry_run,
                _scope_target=_scope_target,
                user_id=user_id,
            )
    manifest = library_cp.manifest or {}
    canonical = await asyncio.to_thread(compile_canonical_manifest, manifest=manifest)
    source_id = str(getattr(library_cp, "id", "") or "")

    # Phase 10 Plan 10-04 — merge-time mirror of the compile-time public-catalog
    # ``kind: custom`` rejection (Architectural Decision 6 — belt-and-suspenders).
    # The compile-time gate at ``compile_canonical_manifest(is_public_catalog=True)``
    # is the primary defense; this MERGE-time check ensures that even when the
    # library OperationalModel was compiled with ``is_public_catalog=False`` (e.g.
    # imported by a non-marketplace pathway), a manifest carrying
    # ``package.publisher_tier == "public_catalog"`` cannot reach an attached
    # OperationalModel if any declared skill is ``kind: custom``.
    pkg_meta = (canonical.get("package") or {}) if isinstance(canonical, dict) else {}
    publisher_tier = str(pkg_meta.get("publisher_tier") or "").strip().lower()
    if publisher_tier == "public_catalog":
        # Inspect both scope-level skill lists — app.skills (app-scope) and
        # track.skills (track-scope per app_bundles_v1.md §4.3).
        canonical_app = (
            (canonical.get("app") or {}) if isinstance(canonical, dict) else {}
        )
        canonical_track = (
            (canonical.get("track") or {}) if isinstance(canonical, dict) else {}
        )
        candidate_skills: List[Dict[str, Any]] = []
        candidate_skills.extend(list(canonical_app.get("skills") or []))
        candidate_skills.extend(list(canonical_track.get("skills") or []))
        custom_keys = [
            str(sk.get("key") or "")
            for sk in candidate_skills
            if isinstance(sk, dict) and str(sk.get("kind") or "").lower() == "custom"
        ]
        if custom_keys:
            raise CustomSkillPublicCatalogRejectedError(
                message=(
                    "Skills with kind: custom are not permitted in the public "
                    f"catalog (skill keys: {custom_keys}). Use kind: declarative "
                    "or publish via a trusted-partner / first-party deployment. "
                    "See app_bundles_v1.md §11."
                ),
                details={
                    "violating_skill_keys": custom_keys,
                    "publisher_tier": publisher_tier,
                    "source_id": source_id,
                },
            )

    if for_space and canonical.get("scope") == "app" and track is None:
        # App-level libraries merge their full manifest into the attached app_node profile.
        from app.services.profile_exports import compile_profile_upgrade_baseline

        target_manifest = await asyncio.to_thread(
            compile_profile_upgrade_baseline, manifest=target_cp.manifest or {}
        )
        merged_tracks: Dict[str, Dict[str, Any]] = {}
        for spec in list(
            ((target_manifest.get("app") or {}).get("tracks") or [])
            + ((canonical.get("app") or {}).get("tracks") or [])
        ):
            key = str(spec.get("key") or "")
            if key:
                merged_tracks[key] = spec
        merged_relations = list(
            (target_manifest.get("app") or {}).get("relations") or []
        )
        for rel in list((canonical.get("app") or {}).get("relations") or []):
            key = str(rel.get("key") or "")
            if key and any(str(r.get("key") or "") == key for r in merged_relations):
                continue
            merged_relations.append(rel)
        merged_track_list = list(merged_tracks.values())
        merged_templates: Dict[str, Dict[str, Any]] = {}
        for spec in list(
            ((target_manifest.get("app") or {}).get("track_templates") or [])
            + ((canonical.get("app") or {}).get("track_templates") or [])
        ):
            key = str(spec.get("key") or "")
            if key:
                merged_templates[key] = spec
        merged_template_list = list(merged_templates.values())
        merged_defaults = {
            **((target_manifest.get("app") or {}).get("defaults") or {}),
            **((canonical.get("app") or {}).get("defaults") or {}),
        }
        if merged_track_list and "provision_prescribed_tracks" not in merged_defaults:
            merged_defaults["provision_prescribed_tracks"] = True
        # Phase 10 Plan 10-03 — merge the v2 operational-layer sections
        # (skills/agents/settings_schema/seeds/permissions/requires_apps).
        # Strategy:
        #   - skills, agents, seeds, requires_apps: list merge with
        #     key-based dedup; later (canonical) wins on key collision.
        #   - settings_schema, permissions: shallow dict replacement;
        #     canonical wins entirely (these are app-level singletons).
        # Public-catalog rejection of kind:custom skills lands in Plan 10-04
        # (merge_library_manifest_into_operational_model mirror check).
        canonical_app = canonical.get("app") or {}
        target_app = target_manifest.get("app") or {}
        merged_skills = _merge_v2_keyed_list(
            target_app.get("skills") or [], canonical_app.get("skills") or []
        )
        merged_agents = _merge_v2_keyed_list(
            target_app.get("agents") or [], canonical_app.get("agents") or []
        )
        merged_requires_apps = _merge_v2_keyed_list(
            target_app.get("requires_apps") or [],
            canonical_app.get("requires_apps") or [],
        )
        # seeds list is keyed by ``track`` (one seed group per track).
        merged_seeds = _merge_v2_keyed_list(
            target_app.get("seeds") or [],
            canonical_app.get("seeds") or [],
            key_field="track",
        )
        merged_settings_schema = (
            canonical_app.get("settings_schema")
            if canonical_app.get("settings_schema")
            else (target_app.get("settings_schema") or {})
        )
        merged_permissions = (
            canonical_app.get("permissions")
            if canonical_app.get("permissions")
            else (target_app.get("permissions") or {})
        )

        # Hook + tool bindings are part of the app's operational layer and
        # MUST survive a library merge — without this they were silently
        # dropped from the rebuilt app block, so an attached operational model lost its
        # bundle hooks/tools and the hook framework registered zero bindings
        # for the workspace (entry-save hooks like hr_leave_balance never
        # fired). Canonical-wins, mirroring permissions/settings_schema.
        merged_hooks = (
            canonical_app.get("hooks")
            if canonical_app.get("hooks")
            else (target_app.get("hooks") or [])
        )
        merged_tools = (
            canonical_app.get("tools")
            if canonical_app.get("tools")
            else (target_app.get("tools") or [])
        )
        # ADR-006 / I-PC-01 — the staging exemption is read off the ATTACHED
        # manifest at write time, so dropping it here silently re-stages every
        # write the App was exempted for. Same failure mode, and the same
        # remedy, as hooks/tools above.
        merged_unstaged_tracks = (
            canonical_app.get("unstaged_tracks")
            if canonical_app.get("unstaged_tracks")
            else (target_app.get("unstaged_tracks") or [])
        )
        # F0 — operations contract + track aliases must survive merge.
        merged_operations = (
            canonical_app.get("operations")
            if canonical_app.get("operations")
            else (target_app.get("operations") or [])
        )
        merged_track_aliases = (
            canonical_app.get("track_aliases")
            if canonical_app.get("track_aliases")
            else (target_app.get("track_aliases") or [])
        )
        # ADR-012 — declared queries + protected_state must survive merge
        # (same failure mode as hooks/tools/operations above).
        merged_queries = (
            canonical_app.get("queries")
            if canonical_app.get("queries")
            else (target_app.get("queries") or [])
        )
        merged_protected_state = (
            canonical_app.get("protected_state")
            if canonical_app.get("protected_state")
            else (target_app.get("protected_state") or {})
        )
        merged_extension_views = (
            canonical_app.get("extension_views")
            if canonical_app.get("extension_views")
            else (target_app.get("extension_views") or [])
        )

        # F2 — App-owned field/view composites must survive merge. Without
        # these, provision_prescribed_tracks recompiles the attached CP and
        # rejects views that reference composite keys (e.g. hello_board).
        merged_field_types = _merge_v2_keyed_list(
            target_manifest.get("field_types") or [],
            canonical.get("field_types") or [],
        )
        merged_view_types = _merge_v2_keyed_list(
            target_manifest.get("view_types") or [],
            canonical.get("view_types") or [],
        )
        merged_plugins = (
            canonical.get("plugins")
            if canonical.get("plugins")
            else (target_manifest.get("plugins") or [])
        )

        target_cp.manifest = {
            "operational_model_schema_version": SCHEMA_VERSION,
            "scope": "app",
            "app": {
                "tracks": merged_track_list,
                "track_templates": merged_template_list,
                "relations": merged_relations,
                "defaults": merged_defaults,
                "home": canonical_app.get("home") or {},
                # v2 operational layer (Plan 10-03 MANIFEST-V2-01)
                "skills": merged_skills,
                "agents": merged_agents,
                "settings_schema": merged_settings_schema,
                "seeds": merged_seeds,
                "permissions": merged_permissions,
                "requires_apps": merged_requires_apps,
                # Operational bindings — see comment above.
                "hooks": merged_hooks,
                "tools": merged_tools,
                # Profile capabilities belong to the incoming package edition.
                # An upgrade that removes a declaration must withdraw it too.
                **{
                    key: canonical_app[key]
                    for key in (
                        "profile_exports",
                        "profile_review",
                        "static_reads",
                        "profile_templates",
                    )
                    if key in canonical_app
                },
                # ADR-006 (I-PC-01) — see comment above.
                "unstaged_tracks": merged_unstaged_tracks,
                # F0 extension contract
                "operations": merged_operations,
                "track_aliases": merged_track_aliases,
                # ADR-012 queryability
                "queries": merged_queries,
                "protected_state": merged_protected_state,
                "extension_views": merged_extension_views,
                **(
                    {
                        "ui_components": canonical_app.get(
                            "ui_components", target_app.get("ui_components", [])
                        )
                    }
                    if "ui_components" in canonical_app or "ui_components" in target_app
                    else {}
                ),
            },
            "package": canonical.get("package") or {},
            "migrations": canonical.get("migrations") or [],
        }
        if merged_field_types:
            target_cp.manifest["field_types"] = merged_field_types
        if merged_view_types:
            target_cp.manifest["view_types"] = merged_view_types
        if merged_plugins:
            target_cp.manifest["plugins"] = merged_plugins
        target_cp.manifest = _append_applied_migrations(
            target_cp.manifest,
            canonical=canonical,
            source_id=source_id or "space_merge",
        )
        # The upgrade preflight uses this exact merge implementation against
        # an in-memory target.  It must observe the effective tenant manifest
        # without saving, materializing graph nodes, or dispatching relations.
        if _dry_run:
            return
        target_cp.updated_at = datetime.now(timezone.utc).isoformat()
        await target_cp.save()
        # Materialize REFERENCES edges for declared app_node relations
        if merged_relations:
            await materialize_app_relations(target_cp, canonical)
        return

    tier = _tier_dict(canonical, for_space=for_space)
    now = datetime.now(timezone.utc).isoformat()

    # Lazy shared-track view repair must not materialize schema/taxonomy or
    # add unrelated CONTAINS edges to the shared template.
    entry_specs: List[Dict[str, Any]] = (
        [] if _materialize_shared_track_only else list(tier.get("entry_types") or [])
    )
    view_specs: List[Dict[str, Any]] = list(tier.get("views") or [])
    previous_views = {
        slug_manifest_key(str(spec.get("key") or "")): spec
        for spec in ((target_cp.manifest or {}).get("track") or {}).get("views") or []
        if isinstance(spec, dict) and spec.get("key")
    }
    taxonomy = {} if _materialize_shared_track_only else (tier.get("taxonomy") or {})
    tag_specs: List[Dict[str, Any]] = []
    for group in list(taxonomy.get("tag_groups") or []):
        gkey = str(group.get("key") or "default")
        for tag in list(group.get("tags") or []):
            tag_specs.append(
                {
                    **tag,
                    "group_key": gkey,
                }
            )

    tid = track.id if track else ""

    pending_entry_type_updates: List[EntryType] = []
    for spec in entry_specs:
        name = spec.get("name") or "Untitled"
        desired_schema = _form_schema_from_entry_type_spec(spec)
        spec_key = str(spec.get("key") or "")
        existing_et: Optional[EntryType] = None
        if tid:
            found = await EntryType.find(
                {"context.name": name, "context.track_id": tid}
            )
            if found:
                existing_et = found[0]
        else:
            for et_node in await target_cp.nodes(edge=[CONTAINS], node=["EntryType"]):
                if isinstance(et_node, EntryType) and str(et_node.name or "") == str(
                    name
                ):
                    existing_et = et_node
                    break
        if existing_et is not None:
            et0 = existing_et
            cur_norm = normalize_entry_type_form_schema(et0.form_schema or {})
            merged_schema, changed = merge_entry_type_schema_from_spec(
                cur_norm,
                desired_schema,
                spec_key=spec_key,
            )
            if changed:
                et0.form_schema = merged_schema
                et0.updated_at = now
                pending_entry_type_updates.append(et0)
            ctx = await target_cp.get_context()
            if not await ctx.find_edges_between(
                target_cp.id, et0.id, edge_class=CONTAINS
            ):
                await target_cp.connect(et0, edge=CONTAINS, added_at=now)
            continue
        et = await EntryType.create(
            name=name,
            icon=spec.get("icon") or "document",
            form_schema=desired_schema,
            track_id=tid,
            is_template=not bool(tid),
            created_at=now,
            updated_at=now,
        )
        await target_cp.connect(et, edge=CONTAINS, added_at=now)
        if _created_entry_type_ids is not None:
            _created_entry_type_ids.append((spec_key, et.id))

    if pending_entry_type_updates:
        from app.services.graph_hydration import bulk_save_nodes

        await bulk_save_nodes(pending_entry_type_updates)

    for spec in tag_specs:
        name = spec.get("name") or "tag"
        if tid:
            existing = await Tag.find({"context.name": name, "context.track_id": tid})
            if existing:
                continue
        tag = await Tag.create(
            name=name,
            color=spec.get("color") or "#6B7280",
            track_id=tid,
            group_key=spec.get("group_key"),
            aliases=list(spec.get("aliases") or []),
            applies_to_entry_types=list(spec.get("applies_to") or []),
            is_template=not bool(tid),
            created_at=now,
        )
        await target_cp.connect(tag, edge=CONTAINS, added_at=now)

    vreg = await get_or_create_views_registry_for_operational_model(
        target_cp, track=track
    )

    defaults = tier.get("defaults") or {}
    default_view_key = slug_manifest_key(str(defaults.get("default_view") or ""))

    # Index existing views by manifest key + track scope so re-merge can patch
    # config in place without conflating shared template rows with per-track copies.
    existing_views_by_key: Dict[str, View] = {}
    legacy_views_by_identity: Dict[str, View] = {}
    from app.services.view_scope import list_scoped_track_views

    scoped_views = (
        await list_scoped_track_views(track.id)
        if track
        else await vreg.nodes(edge=[CATALOGS], node=["View"])
    )
    for ev in scoped_views:
        if not isinstance(ev, View):
            continue
        ev_cfg = ev.config or {}
        ev_key = slug_manifest_key(str(ev_cfg.get("_manifest_view_key") or ""))
        ev_tid = str(getattr(ev, "track_id", "") or "")
        if ev_key:
            scope_key = f"{ev_key}::{ev_tid}" if ev_tid else f"{ev_key}::__template__"
            if scope_key not in existing_views_by_key:
                existing_views_by_key[scope_key] = ev
        # Earlier scaffold operations persisted their views directly, before
        # a later profile materialization assigned ``_manifest_view_key``.
        # Retain a type-and-name index for those unkeyed rows so the manifest
        # adopts and upgrades them instead of creating a user-visible clone.
        if not ev_key:
            identity = _view_materialization_identity(
                name=str(getattr(ev, "name", "") or ""),
                view_type=str(getattr(ev, "type", "") or ""),
                track_id=ev_tid,
            )
            legacy_views_by_identity.setdefault(identity, ev)

    pending_view_updates: List[View] = []
    created_track_views: List[View] = []
    for spec_index, spec in enumerate(view_specs):
        vname = spec.get("name") or "View"
        view_type = spec.get("view_type") or spec.get("type") or "feed"
        view_config = materialize_view_config_from_spec(spec)
        view_config["default_tab_order"] = default_tab_order_for(spec, spec_index)
        raw_vk = str(spec.get("key") or "").strip()
        spec_key = slug_manifest_key(raw_vk) if raw_vk else ""
        if default_view_key:
            is_def = bool(spec_key) and spec_key == default_view_key
        else:
            is_def = bool(spec.get("is_default", False))
        raw_etk: List[str] = []
        for v in list(spec.get("entry_type_keys") or spec.get("entry_types") or []):
            slug = slug_manifest_key(str(v))
            if slug and slug not in raw_etk:
                raw_etk.append(slug)
        raw_default_etk = slug_manifest_key(str(spec.get("default_entry_type") or ""))
        raw_hidden = bool(spec.get("hidden", False))
        normalized_config = normalize_view_config(view_type, view_config)

        patch_key: Optional[str] = None
        if spec_key:
            if track:
                patch_key = f"{spec_key}::{track.id}"
            else:
                patch_key = f"{spec_key}::__template__"
        existing_view = existing_views_by_key.get(patch_key) if patch_key else None
        if existing_view is None and track:
            # Adopt an unkeyed row at most once: two specs that share a name
            # and type (a page copy of a tab view) must not both claim it.
            existing_view = legacy_views_by_identity.pop(
                _view_materialization_identity(
                    name=str(vname),
                    view_type=str(view_type),
                    track_id=str(track.id),
                ),
                None,
            )
        # What the manifest says about this view's visibility is remembered
        # on the view (``_manifest_hidden``). A library update changes the
        # view's ``hidden`` only when that manifest value changes, so an App
        # can retire a tab (or bring one back) while a person's own show or
        # hide choice survives later updates. A view without the marker is
        # treated as previously shown by the manifest.
        normalized_config["_manifest_hidden"] = raw_hidden
        if local_default_id is not None:
            is_def = existing_view is not None and existing_view.id == local_default_id
        if existing_view is not None:
            if _materialize_shared_track_only:
                # A lazy repair fills missing template rows. Existing saved
                # Views belong to this Track and retain all local choices;
                # only an explicit model/package merge may update them.
                continue
            ev = existing_view
            normalized_config = keep_person_tab_order(ev.config, normalized_config)
            previous_spec = previous_views.get(spec_key)
            if (
                view_type == "table"
                and ev.type == "table"
                and previous_spec is not None
                and str(
                    previous_spec.get("view_type")
                    or previous_spec.get("type")
                    or "feed"
                )
                == "table"
                and "columns" in (ev.config or {})
            ):
                previous_config = normalize_view_config(
                    "table", materialize_view_config_from_spec(previous_spec)
                )
                if ev.config["columns"] != previous_config.get("columns"):
                    # Compare with the prior package defaults, not the new
                    # columns: untouched views follow upgrades while a saved
                    # personal column choice survives both upgrade and retry.
                    normalized_config["columns"] = copy.deepcopy(ev.config["columns"])
                    normalize_view_config("table", normalized_config)
            dirty = False
            was_manifest_hidden = bool((ev.config or {}).get("_manifest_hidden", False))
            if (
                raw_hidden != was_manifest_hidden
                and bool(getattr(ev, "hidden", False)) != raw_hidden
            ):
                ev.hidden = raw_hidden
                dirty = True
            if str(ev.name or "") != str(vname):
                ev.name = str(vname)
                dirty = True
            if str(getattr(ev, "type", "") or "feed") != str(view_type):
                ev.type = str(view_type)
                dirty = True
            if (ev.config or {}) != normalized_config:
                ev.config = normalized_config
                dirty = True
            if list(getattr(ev, "entry_type_keys", None) or []) != raw_etk:
                ev.entry_type_keys = raw_etk
                dirty = True
            if str(getattr(ev, "default_entry_type_key", "") or "") != raw_default_etk:
                ev.default_entry_type_key = raw_default_etk
                dirty = True
            if bool(getattr(ev, "is_default", False)) != is_def:
                ev.is_default = is_def
                dirty = True
            if dirty:
                ev.updated_at = now
                pending_view_updates.append(ev)
            continue
        if track:
            new_v = await create_track_view(
                track,
                name=vname,
                type=view_type,
                config=normalized_config,
                track_id=track.id,
                operational_model_id=target_cp.id,
                entry_type_keys=raw_etk,
                default_entry_type_key=raw_default_etk,
                is_default=is_def,
                hidden=raw_hidden,
                created_by=track.owner_id or "",
                created_at=now,
                updated_at=now,
            )
            await catalog_view_under_track(track, new_v)
            created_track_views.append(new_v)
        else:
            new_v = await View.create(
                name=vname,
                type=view_type,
                config=normalized_config,
                track_id="",
                operational_model_id=target_cp.id,
                entry_type_keys=raw_etk,
                default_entry_type_key=raw_default_etk,
                is_template=True,
                is_default=is_def,
                hidden=raw_hidden,
                created_by="",
                created_at=now,
                updated_at=now,
            )
            await ensure_catalog_edge(vreg, new_v)

    if pending_view_updates:
        from app.services.graph_hydration import bulk_save_nodes

        await bulk_save_nodes(pending_view_updates)

    if track and taxonomy:
        await seed_taxonomy_for_track(
            track=track,
            operational_model=target_cp,
            runtime_tier=tier,
        )

    if not _materialize_shared_track_only:
        target_cp.manifest = _merge_track_tier_into_manifest(
            target_cp.manifest or {}, canonical, tier
        )
        target_cp.manifest = _append_applied_migrations(
            target_cp.manifest,
            canonical=canonical,
            source_id=source_id or "track_merge",
        )
        target_cp.updated_at = now
        await target_cp.save()

    if track:
        await synchronize_track_view_default_flags(track)
        from app.services.operational_model_runtime import (
            write_view_entry_type_constraints_from_manifest,
        )

        vreg = await get_or_create_views_registry_for_operational_model(
            target_cp, track=track
        )
        views = (
            created_track_views
            if _materialize_shared_track_only
            else await list_scoped_track_views(track.id)
        )
        await write_view_entry_type_constraints_from_manifest(track, list(views or []))


class _InMemoryLibraryManifest:
    __slots__ = ("manifest",)

    def __init__(self, manifest: Dict[str, Any]):
        self.manifest = manifest


class _InMemoryMergeTarget:
    """Minimal target for calculating an App-library merge without writes."""

    __slots__ = ("manifest", "updated_at")

    def __init__(self, manifest: Dict[str, Any]):
        self.manifest = dict(manifest or {})
        self.updated_at = ""

    async def save(self) -> None:
        """Satisfy the merge target shape; dry-run exits before persistence."""


async def preview_effective_app_manifest_after_library_merge(
    *,
    target_manifest: Dict[str, Any],
    library_cp: OperationalModel,
    target_profile: Optional[OperationalModel] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Calculate the effective App manifest produced by a library update.

    This intentionally delegates to ``merge_library_manifest_into_operational_model``
    in dry-run mode instead of maintaining a second, subtly divergent merge
    algorithm.  It includes package dependency merges but performs no graph
    writes or relation materialization.
    """

    target = _InMemoryMergeTarget(target_manifest)
    await merge_library_manifest_into_operational_model(
        library_cp,
        target,  # type: ignore[arg-type]
        track=None,
        for_space=True,
        _dry_run=True,
        _scope_target=target_profile,
        user_id=user_id,
    )
    return await asyncio.to_thread(compile_canonical_manifest, manifest=target.manifest)


def _track_spec_to_library_manifest_dict(
    track_spec: Dict[str, Any],
) -> Dict[str, Any]:
    tier = {
        k: v
        for k, v in track_spec.items()
        if k
        not in (
            "provision_on_create",
            "nav_visible",
            "key",
            "name",
            "description",
            "icon",
        )
    }
    # App-owned view composites (F2) compile to ``view_type: <composite_key>``
    # plus ``composite.base``. Track-scope recompile has no ``view_types[]``,
    # so resolve to the base primitive here while keeping composite metadata.
    raw_views = list(tier.get("views") or [])
    resolved_views: List[Dict[str, Any]] = []
    for raw in raw_views:
        if not isinstance(raw, dict):
            continue
        view = dict(raw)
        composite = view.get("composite")
        if isinstance(composite, dict):
            base = str(composite.get("base") or "").strip()
            if base:
                view["view_type"] = base
        resolved_views.append(view)
    if resolved_views:
        tier = {**tier, "views": resolved_views}
    return {
        "operational_model_schema_version": SCHEMA_VERSION,
        "scope": "track",
        "track": tier,
    }


@asynccontextmanager
async def _template_refresh_scope(workspace_id: str) -> AsyncIterator[None]:
    """Order schema/presentation copies against exclusive metadata writers.

    Refresh does not change grants, visibility, roles or the active definition.
    Keep an admitted command's existing mode; never upgrade a shared holder.
    Track provisioning, which creates ownership grants, remains exclusive.
    """
    from app.services.app_operations.transaction_scope import (
        graph_transaction_available,
    )

    if graph_transaction_available():
        from app.services.authorization_scope import authorization_scope

        async with authorization_scope(
            workspace_id, authority_mutation=False, shared=None
        ):
            yield
    else:
        from app.services.entry_write_scope import entry_write_scope

        async with entry_write_scope(f"workspace-membership:{workspace_id}"):
            yield


async def refresh_app_track_template_materialization(
    app_node: App,
    template_key: str,
) -> Optional[OperationalModel]:
    """Refresh a template under the same fence as Track metadata edits."""
    async with _template_refresh_scope(app_node.workspace_id):
        current = await _current_materialization_app(app_node)
        result = await _refresh_app_track_template_materialization(
            current, template_key
        )
    if result is not None:
        from jvspatial.core.context import get_default_context

        await result.set_context(get_default_context())
    return result


async def _current_materialization_app(app_node: App) -> App:
    """Rebind current primary data after entering a task-owned write fence."""
    from jvspatial.core.context import get_default_context

    from app.services.authority_facts import primary_node_record

    graph = get_default_context()
    row = await primary_node_record(graph.database, App, app_node.id)
    if row is None:
        raise ResourceNotFoundError(message="App not found")
    current = await graph._deserialize_entity(App, row)
    if current.workspace_id != app_node.workspace_id:
        raise ResourceNotFoundError(message="App scope changed")
    return current


async def _refresh_app_track_template_materialization(
    app_node: App,
    template_key: str,
) -> Optional[OperationalModel]:
    """Re-merge one ``app.track_templates[]`` spec onto its template OperationalModel.

    Anchor tracks share the per-app template CP by reference; patching views and
    entry types on that CP propagates Planner-style kanban config to every
    anchored sibling track under the App.
    """
    from app.services.operational_model_compile import (
        find_app_track_template_spec_by_key,
    )
    from app.services.operational_model_graph import (
        _resolve_or_create_template_operational_model,
    )

    template_key = str(template_key or "").strip()
    if not template_key:
        return None
    app_cp = await get_app_attached_operational_model(app_node)
    if app_cp is None or not app_cp.manifest:
        return None
    canonical = await asyncio.to_thread(
        compile_canonical_manifest, manifest=dict(app_cp.manifest or {})
    )
    template_spec = find_app_track_template_spec_by_key(canonical, template_key)
    if template_spec is None:
        return None
    now = datetime.now(timezone.utc).isoformat()
    template_cp = await _resolve_or_create_template_operational_model(
        app_node=app_node,
        template_key=template_key,
        template_spec=template_spec,
        now=now,
    )
    shim = _InMemoryLibraryManifest(
        _track_spec_to_library_manifest_dict(
            {**template_spec, "key": template_key},
        )
    )
    await merge_library_manifest_into_operational_model(
        shim, template_cp, track=None, for_space=False
    )
    # Tracks already spawned from this template follow its list visibility too (an update reaches old records).
    desired_nav = bool(template_spec.get("nav_visible", True))
    for spawned in await app_node.nodes(edge=["CONTAINS"], node=["Track"]):
        if str(getattr(spawned, "template_id", "") or "") != template_key:
            continue
        dirty = sync_track_description_from_manifest(
            spawned, str(template_spec.get("description") or "")
        )
        if bool(getattr(spawned, "nav_visible", True)) != desired_nav:
            spawned.nav_visible = desired_nav
            dirty = True
        if dirty:
            await spawned.save()
    template_icon = str(template_spec.get("icon") or "")
    if template_icon:
        for spawned in await app_node.nodes(edge=["CONTAINS"], node=["Track"]):
            if (
                str(getattr(spawned, "template_id", "") or "") == template_key
                and not (getattr(spawned, "icon", "") or "")
                and not getattr(spawned, "icon_overridden", False)
            ):
                spawned.icon = template_icon
                await spawned.save()
    return template_cp


async def refresh_all_app_track_template_materializations(app_node: App) -> int:
    """Re-merge every declared ``app.track_templates[]`` entry for ``app_node``."""
    app_cp = await get_app_attached_operational_model(app_node)
    if app_cp is None or not app_cp.manifest:
        return 0
    canonical = await asyncio.to_thread(
        compile_canonical_manifest, manifest=dict(app_cp.manifest or {})
    )
    templates = list((canonical.get("app") or {}).get("track_templates") or [])
    count = 0
    for raw in templates:
        spec = raw if isinstance(raw, dict) else {}
        key = str(spec.get("key") or "").strip()
        if not key:
            continue
        if await refresh_app_track_template_materialization(app_node, key):
            count += 1
    return count


async def apply_space_track_spec_to_track(
    track: Track,
    track_spec: Dict[str, Any],
    *,
    _created_entry_type_ids: list[tuple[str, str]] | None = None,
) -> None:
    """Materialize manifest tier (entry types, views, taxonomy) onto a real track."""
    from app.services.app_graph import ensure_track_attached_operational_model

    tcp = await get_track_attached_operational_model(track)
    if not tcp:
        skip_bootstrap = bool(getattr(track, "template_id", None))
        tcp = await ensure_track_attached_operational_model(
            track,
            skip_default_bootstrap=skip_bootstrap,
        )
    shim = _InMemoryLibraryManifest(_track_spec_to_library_manifest_dict(track_spec))
    await merge_library_manifest_into_operational_model(
        shim,
        tcp,
        track,
        for_space=False,
        _created_entry_type_ids=_created_entry_type_ids,
    )


def sync_track_description_from_manifest(
    track: Any, desired: str, previous: str = ""
) -> bool:
    """Refresh a Track's description from the manifest unless a person edited it.

    The stored description counts as manifest-owned while it is empty, equals the
    text last written from the manifest (``purpose_from_manifest``), already equals
    the new text, or equals the previous package's text for that Track (for Tracks made before that was
    recorded). Anything else was edited by a person and is left alone. Returns True
    when the Track changed.
    """
    desired = (desired or "").strip()
    if not desired:
        return False
    current = str(getattr(track, "purpose", "") or "").strip()
    written = str(getattr(track, "purpose_from_manifest", "") or "").strip()
    owned = (
        not current
        or current == desired
        or current == written
        or (previous and current == previous)
    )
    changed = False
    if owned and current != desired:
        track.purpose = desired
        changed = True
    if owned and written != desired:
        track.purpose_from_manifest = desired
        changed = True
    return changed


async def _previous_track_descriptions(app_node: Any) -> Dict[str, str]:
    """Track descriptions of the package this App was installed or last updated from."""
    try:
        from app.services.application_definitions import (
            get_active_application_definition,
        )

        definition = await get_active_application_definition(
            app_node, repair_legacy_pointer=False
        )
    except Exception:  # noqa: BLE001 - history is optional
        return {}
    base = dict(getattr(definition, "base_package_manifest", None) or {})
    out: Dict[str, str] = {}
    for raw in ((base.get("app") or {}).get("tracks")) or []:
        if isinstance(raw, dict) and raw.get("key"):
            out[str(raw["key"])] = str(raw.get("description") or "").strip()
    return out


async def provision_prescribed_tracks_from_app_manifest(
    app_node: App,
    owner_user_id: str,
    *,
    _fresh_install_tracks: list[MaterializedTrack] | None = None,
) -> None:
    """Serialize package defaults with explicit Track metadata choices."""
    from app.services.membership_write_scope import membership_write_scope

    async with membership_write_scope(
        app_node.workspace_id, principal_ids=(owner_user_id,)
    ):
        current = await _current_materialization_app(app_node)
        await _provision_prescribed_tracks_from_app_manifest(
            current, owner_user_id, _fresh_install_tracks=_fresh_install_tracks
        )


async def _provision_prescribed_tracks_from_app_manifest(
    app_node: App,
    owner_user_id: str,
    *,
    _fresh_install_tracks: list[MaterializedTrack] | None = None,
) -> None:
    """Create tracks from ``app.tracks`` when package flags allow (app_node apply only)."""
    from app.api.validators import validate_track_visibility_workspace

    sacp = await get_app_attached_operational_model(app_node)
    if not sacp or not sacp.manifest:
        return
    canonical = await asyncio.to_thread(
        compile_canonical_manifest, manifest=dict(sacp.manifest)
    )
    if not app_manifest_provisioning_enabled(canonical):
        return
    user = await get_user_node(owner_user_id)
    existing = await app_node.nodes(edge=["CONTAINS"], node=["Track"])
    used_template_keys = {
        str(t.template_id) for t in existing if getattr(t, "template_id", None)
    }
    from app.schemas.creation_description import validate_new_package_track_descriptions

    try:
        validate_new_package_track_descriptions(canonical, used_template_keys)
    except ValueError as exc:
        raise BadRequestError(message=str(exc)) from exc
    previous_descriptions = await _previous_track_descriptions(app_node)
    for raw_spec in (canonical.get("app") or {}).get("tracks") or []:
        spec = raw_spec if isinstance(raw_spec, dict) else {}
        if not bool(spec.get("provision_on_create", True)):
            continue
        key = str(spec.get("key") or "")
        if not key:
            continue
        if key in used_template_keys:
            # Track already materialized (reinstall / reuse / update) —
            # re-apply the spec so drifted or legacy nodes reconcile with
            # the manifest. Idempotent: the adopt branches inside
            # apply_space_track_spec_to_track match by name/key and heal
            # pre-manifest-key EntryTypes instead of duplicating them.
            existing_track = next(
                (
                    t
                    for t in existing
                    if str(getattr(t, "template_id", "") or "") == key
                ),
                None,
            )
            if existing_track is not None:
                # Track display-name sync — a manifest rename (e.g. a
                # track prefixed with its app's country name to avoid
                # colliding, workspace-wide, with a same-titled track from
                # a sibling app) previously never reached an already-
                # provisioned Track node; only entry types/views/taxonomy
                # got reconciled via apply_space_track_spec_to_track below,
                # same class of gap as the App-node name/description sync
                # fix in update_app_from_library.
                new_name = str(spec.get("name") or "").strip()
                desired_nav = bool(spec.get("nav_visible", True))
                dirty = False
                if new_name and existing_track.title != new_name:
                    existing_track.title = new_name
                    dirty = True
                if bool(getattr(existing_track, "nav_visible", True)) != desired_nav:
                    existing_track.nav_visible = desired_nav
                    dirty = True
                # The package's icon is a default: a Track that already has one (set by a person) keeps it.
                if (
                    spec.get("icon")
                    and not (getattr(existing_track, "icon", "") or "")
                    and not getattr(existing_track, "icon_overridden", False)
                ):
                    existing_track.icon = str(spec["icon"])
                    dirty = True
                if sync_track_description_from_manifest(
                    existing_track,
                    str(spec.get("description") or "").strip(),
                    previous_descriptions.get(key, ""),
                ):
                    dirty = True
                if dirty:
                    await existing_track.save()
                await apply_space_track_spec_to_track(existing_track, spec)
            continue
        now = datetime.now(timezone.utc).isoformat()
        # New provisioned Tracks start private. Explicit App collaborators
        # retain capped cascade access; Workspace/Public audiences need a
        # separate authorized visibility choice on the Track.
        resolved_vis = "private"
        # Inherit the parent App's workspace_id (single-parent rule).
        from app.services.workspace_resolver import (
            resolve_workspace_id_for_user_node,
        )

        track_workspace_id = (getattr(app_node, "workspace_id", "") or "") or (
            await resolve_workspace_id_for_user_node(user=user) if user else ""
        )
        await validate_track_visibility_workspace(resolved_vis, track_workspace_id)
        track = await Track.create(
            title=str(spec.get("name") or key),
            owner_id=owner_user_id,
            purpose=str(spec.get("description") or "").strip(),
            purpose_from_manifest=str(spec.get("description") or "").strip(),
            icon=str(spec.get("icon") or ""),
            visibility=resolved_vis,
            template_id=key,
            workspace_id=track_workspace_id,
            nav_visible=bool(spec.get("nav_visible", True)),
            created_at=now,
            updated_at=now,
        )
        if user:
            await user.connect(track, edge=OWNS, role="owner", granted_at=now)
        await catalog_track(track)
        created_types: list[tuple[str, str]] | None = (
            [] if _fresh_install_tracks is not None else None
        )
        await apply_space_track_spec_to_track(
            track, spec, _created_entry_type_ids=created_types
        )

        # NOTE: a prescribed-track spec may declare ``public_share`` in its
        # source manifest, but ``compile_canonical_manifest`` does not carry
        # that key onto the compiled track spec, and ``spec`` here is compiled.
        # There used to be an auto-mint branch on ``spec.get("public_share")``;
        # it was unreachable, and reachable would have been worse than useless:
        # share tokens are hash-only and disclosed once at mint, so a mint with
        # no recipient discards the only usable copy of the token while leaving
        # a link that is neither revoked nor expired. That makes
        # ``_track_has_active_public_share`` report the track as publicly
        # shared — exposing its entries as anonymous relation candidates via a
        # sibling track's share — with no way for the owner to obtain a working
        # URL, since the enable path returns ``token: None`` whenever an active
        # link already exists.
        #
        # If manifest-declared public sharing is wanted, it needs compiler
        # support AND an explicit-enable design; auto-publishing a freshly
        # provisioned track to anonymous callers as an install side effect is
        # not a decision to make silently.
        # See tests/test_provisioned_public_share.py for the guard.
        ctx = await app_node.get_context()
        if not await ctx.find_edges_between(app_node.id, track.id, edge_class=CONTAINS):
            await app_node.connect(track, edge=CONTAINS, added_at=now)
        if _fresh_install_tracks is not None and created_types is not None:
            from app.services.installed_materialization_origin import MaterializedTrack

            _fresh_install_tracks.append(
                MaterializedTrack(key, track.id, tuple(created_types))
            )
        used_template_keys.add(key)

    from app.services.bundle_post_seed import run_bundle_post_seed

    await run_bundle_post_seed(app_node, owner_user_id)
