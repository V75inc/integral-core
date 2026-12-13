"""App record pages do bounded work; counts retain live ordinary authority."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.errors import BadRequestError
from app.models.edges import COLLABORATES_ON, CONTAINS, EXCLUDED_FROM
from app.models.nodes import Entry, EntryType
from app.services import app_record_read as record_read
from app.services.app_operations.context import OperationContext
from tests.test_resource_location import graph, sibling

pytestmark = [pytest.mark.asyncio]


async def setup():
    user, ws, app, track, entry = await graph()
    ctx = OperationContext(
        user_id=user.id, workspace_id=ws.id, scope="tool", app_id=app.id, read_only=True
    )
    return user, ws, app, track, entry, ctx


async def test_page_does_not_hydrate_or_count_the_whole_track(monkeypatch):
    _, _, _, track, entry, ctx = await setup()
    for n in range(35):
        row = await Entry.create(
            title=f"Row {n}", track_id=track.id, custom_fields={"stage": "open"}
        )
        await track.connect(row, edge=CONTAINS)
    hydrate = record_read.hydrate_records
    sizes = []

    async def measured(records):
        sizes.append(len(records))
        return await hydrate(records)

    monkeypatch.setattr(record_read, "hydrate_records", measured)
    page = await ctx.read_entry_records({"track": track.title, "limit": 5})
    assert page["count"] is None and not page["count_is_exact"]
    assert page["returned_count"] == 5 and page["truncated"] and page["next_cursor"]
    assert sizes == [5]
    second = await ctx.read_entry_records(
        {"track": track.title, "limit": 5, "cursor": page["next_cursor"]}
    )
    assert not {r["id"] for r in page["rows"]} & {r["id"] for r in second["rows"]}
    assert sizes == [5, 5]
    with pytest.raises(BadRequestError):
        await ctx.read_entry_records(
            {"track": track.title, "limit": 6, "cursor": page["next_cursor"]}
        )


async def test_count_streams_raw_windows_without_entry_hydration(monkeypatch):
    _, _, _, track, _, ctx = await setup()
    for n in range(52):
        row = await Entry.create(
            title=f"Row {n}",
            track_id=track.id,
            custom_fields={"stage": "open" if n % 2 else "closed"},
        )
        await track.connect(row, edge=CONTAINS)
    monkeypatch.setattr(
        record_read,
        "hydrate_records",
        AsyncMock(side_effect=AssertionError("no node hydration")),
    )
    result = await ctx.read_entry_records(
        {"track": track.title, "count_only": True, "group_by": "stage"}
    )
    assert result["count"] == 53 and result["count_is_exact"]
    assert result["groups"] == {"closed": 26, "open": 26, "(missing)": 1}
    assert result["source_urls"] == [f"/tracks/{track.id}"]


async def test_grouping_defaults_to_count_only_but_rejects_explicit_false():
    """A grouped read is an exact count unless the caller contradicts it."""
    _, _, _, track, _, ctx = await setup()
    row = await Entry.create(
        title="Grouped record", track_id=track.id, custom_fields={"stage": "open"}
    )
    await track.connect(row, edge=CONTAINS)
    result = await ctx.read_entry_records({"track": track.title, "group_by": "stage"})
    explicit = await ctx.read_entry_records(
        {"track": track.title, "group_by": "stage", "count_only": True}
    )
    assert result == explicit
    assert result["count_is_exact"] and result["groups"]["open"] == 1
    with pytest.raises(BadRequestError, match="Grouped counts require count_only"):
        await ctx.read_entry_records(
            {"track": track.title, "group_by": "stage", "count_only": False}
        )


async def test_page_and_count_keep_current_denials_and_app_state():
    user, ws, app, track, entry, ctx = await setup()
    await sibling(user, ws)
    await user.connect(entry, edge=EXCLUDED_FROM)
    assert (await ctx.read_entry_records({"track": track.title, "count_only": True}))[
        "count"
    ] == 0
    assert not (
        await ctx.read_entry_records({"track": track.title, "fields": ["status"]})
    )["rows"]
    await user.connect(entry, edge=COLLABORATES_ON, role="viewer")
    assert (await ctx.read_entry_records({"track": track.title, "count_only": True}))[
        "count"
    ] == 1
    page = await ctx.read_entry_records({"track": track.title})
    assert [r["id"] for r in page["rows"]] == [entry.id]
    app.lifecycle_state = "paused"
    await app.save()
    assert not (await ctx.read_entry_records({"track": track.title}))["ok"]


async def test_type_predicate_precedes_record_selection_and_no_type_fallback(
    monkeypatch,
):
    _, _, _, track, _, ctx = await setup()
    et = await EntryType.create(
        name="Wanted",
        track_id=track.id,
        form_schema={"_manifest_entry_type_key": "wanted"},
    )
    await track.connect(et, edge=CONTAINS)
    row = await Entry.create(
        title="Selected",
        track_id=track.id,
        type_id=et.id,
        custom_fields={"status": "Open"},
    )
    await track.connect(row, edge=CONTAINS)
    result = await ctx.read_entry_records(
        {
            "track": track.title,
            "entry_type": "wanted",
            "count_only": True,
            "filters": {"status": "open"},
        }
    )
    assert result["count"] == 1
    with pytest.raises(BadRequestError, match="not evidence of zero records"):
        await ctx.read_entry_records(
            {"track": track.title, "entry_type": "other", "count_only": True}
        )
    other = await EntryType.create(
        name="Empty known type",
        track_id=track.id,
        form_schema={"_manifest_entry_type_key": "other"},
    )
    await track.connect(other, edge=CONTAINS)
    empty = await ctx.read_entry_records(
        {"track": track.title, "entry_type": "other", "count_only": True}
    )
    assert empty["count"] == 0


async def test_requires_bound_app():
    from app.services.hooks.registry import ToolContext

    _, ws, _, track, _, ctx = await setup()
    with pytest.raises(BadRequestError):
        await ToolContext(
            user_id=ctx.user_id, workspace_id=ws.id, scope="tool"
        ).read_entry_records({"track": track.title})


async def test_scalar_sort_is_numeric_before_paging_and_keeps_missing_last():
    _, _, _, track, _, ctx = await setup()
    ids = []
    for v in ["9", "100", None, "20"]:
        row = await Entry.create(
            title=str(v), track_id=track.id, custom_fields={"value": v}
        )
        await track.connect(row, edge=CONTAINS)
        ids.append(row.id)
    first = await ctx.read_entry_records(
        {"track": track.title, "sort_by": "value", "sort_direction": "desc", "limit": 2}
    )
    assert [r["id"] for r in first["rows"]] == [ids[1], ids[3]]
    second = await ctx.read_entry_records(
        {
            "track": track.title,
            "sort_by": "value",
            "sort_direction": "desc",
            "limit": 2,
            "cursor": first["next_cursor"],
        }
    )
    assert second["rows"][0]["id"] == ids[0]


async def test_legacy_app_read_pushes_literal_type_selection_before_hydration(
    monkeypatch,
):
    _, _, _, track, _, ctx = await setup()
    types = []
    for key in ["item_one", "item-one"]:
        kind = await EntryType.create(
            name=key, track_id=track.id, form_schema={"_manifest_entry_type_key": key}
        )
        await track.connect(kind, edge=CONTAINS)
        types.append(kind)
    wanted = await Entry.create(
        title="Exact type", track_id=track.id, type_id=types[0].id
    )
    await track.connect(wanted, edge=CONTAINS)
    for number in range(20):
        other = await Entry.create(
            title=f"Other type {number}", track_id=track.id, type_id=types[1].id
        )
        await track.connect(other, edge=CONTAINS)
    from app.services import entry_access_projection as projection

    hydrate = projection.hydrate_records
    sizes = []

    async def observed(records):
        sizes.append(len(records))
        return await hydrate(records)

    monkeypatch.setattr(projection, "hydrate_records", observed)
    selected = await ctx.find_entries_in_track_type(track.title, entry_type="item_one")
    assert [record.id for record in selected] == [wanted.id]
    assert sum(sizes) == 1
    with pytest.raises(BadRequestError, match="not evidence of zero records"):
        await ctx.find_entries_in_track_type(track.title, entry_type="unknown")
    # The retained workspace-level compatibility path also preserves literal
    # declarations; only an unkeyed legacy display name permits slug matching.
    from app.services.hooks.registry import ToolContext

    unbound_ctx = ToolContext(
        user_id=ctx.user_id,
        workspace_id=ctx.workspace_id,
        scope=f"ws:{ctx.workspace_id}",
    )
    assert not hasattr(unbound_ctx, "app_id")
    unbound = await unbound_ctx.find_entries_in_track_type(
        track.title, entry_type="item_one"
    )
    assert [record.id for record in unbound] == [wanted.id]


async def test_track_lookup_preserves_legacy_label_equivalence():
    from app.models.nodes import Track
    from app.services.app_graph import catalog_track
    from app.services.operational_model_compile import _slug

    _, ws, app, original, _, ctx = await setup()
    labels = [
        "Renewals 2026",
        "renewals_2026",
        "İtem",
        "i_tem",
        "Kelvin",
        "Kelvin",
        "文書",
        "!!!",
    ]
    tracks = [original]
    for title in labels:
        track = await Track.create(title=title, workspace_id=ws.id)
        await catalog_track(track)
        await app.connect(track, edge=CONTAINS)
        tracks.append(track)
    for title in ["renewals-2026", "i_tem", "kelvin", "文書"]:
        selected = await ctx._tracks_by_title(title)
        assert {track.id for track in selected} == {
            track.id for track in tracks if _slug(track.title) == _slug(title)
        }, title


@pytest.mark.parametrize(
    "params",
    [{"track": "Notes", "limit": 51}, {"track": "Notes", "extra": "private-input"}],
)
async def test_invalid_record_parameters_are_repairable_without_input_echo(params):
    with pytest.raises(BadRequestError, match="Invalid record query") as error:
        await record_read.read_app_records(
            SimpleNamespace(app_id="n.WorkspaceApp.test"), params
        )
    assert "private-input" not in str(error.value)


async def test_stable_key_literal_search_and_selected_ids_are_bounded(monkeypatch):
    _, _, _, track, _, ctx = await setup()
    track.relation_type_key = "records"
    track.title = "Renamed collection"
    await track.save()
    rows = []
    for n in range(225):
        row = await Entry.create(
            title=f"Record {n}",
            track_id=track.id,
            custom_fields={"email": f"person{n}@example.test"},
        )
        await track.connect(row, edge=CONTAINS)
        rows.append(row)
    rows[-1].custom_fields["email"] = "literal.*[value]@example.test"
    await rows[-1].save()
    hydrate = record_read.hydrate_records
    sizes = []

    async def measured(records):
        sizes.append(len(records))
        return await hydrate(records)

    monkeypatch.setattr(record_read, "hydrate_records", measured)
    selection = {"track_key": "records", "limit": 20, "fields": ["email"]}
    page = await ctx.read_entry_records(
        {
            **selection,
            "text_search": {"value": "LITERAL.*[VALUE]", "fields": ["title", "email"]},
        }
    )
    assert [r["id"] for r in page["rows"]] == [rows[-1].id]
    assert sizes == []
    page = await ctx.read_entry_records({**selection, "ids": [rows[210].id]})
    assert [r["id"] for r in page["rows"]] == [rows[210].id]
    assert (await ctx.read_entry_records({**selection, "ids": []}))["rows"] == []
    first = await ctx.read_entry_records(selection)
    with pytest.raises(BadRequestError):
        await ctx.read_entry_records(
            {
                **selection,
                "cursor": first["next_cursor"],
                "text_search": {"value": "other", "fields": ["email"]},
            }
        )
    assert sizes == []  # explicit fields never construct Entry entities


async def test_include_values_intersects_scope_and_exact_field_values():
    user, _, _, track, _, ctx = await setup()
    ids = []
    for code in ("B-01", "B-02", "b-01", "B-03"):
        row = await Entry.create(
            title=code, track_id=track.id, custom_fields={"code": code}
        )
        await track.connect(row, edge=CONTAINS)
        ids.append(row.id)
    request = {
        "track": track.title,
        "fields": ["code"],
        "include_values": {"code": ["B-01", "B-02"]},
    }
    assert {r["id"] for r in (await ctx.read_entry_records(request))["rows"]} == set(
        ids[:2]
    )
    await user.connect(await Entry.get(ids[1]), edge=EXCLUDED_FROM)
    assert [r["id"] for r in (await ctx.read_entry_records(request))["rows"]] == ids[:1]
    for invalid in ([], ["x"] * 51, [{"$ne": "other"}]):
        with pytest.raises(BadRequestError):
            await ctx.read_entry_records(
                {**request, "include_values": {"code": invalid}}
            )
