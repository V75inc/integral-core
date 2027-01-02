from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import entry_listing as listing
from app.services import view_scope

pytestmark = pytest.mark.asyncio
CODE = "Site/Crate 12-A"


def table(**overrides):
    data = dict(
        track_id="track",
        type="table",
        hidden=False,
        is_template=False,
        entry_type_keys=["sale"],
        config={"columns": [{"field": "custom_fields.asset_tag", "exact_match": True}]},
    )
    return SimpleNamespace(**(data | overrides))


async def test_exact_fields_only_scoped_columns(monkeypatch):
    loader = AsyncMock(
        return_value=[
            table(hidden=True),
            table(is_template=True),
            table(track_id="different"),
            table(type="feed"),
            table(entry_type_keys=[]),
            table(config={"columns": [{"field": "custom_fields.client_email"}]}),
            table(
                config={
                    "columns": [
                        {
                            "field": "custom_fields.ticket_id",
                            "exact_match": True,
                            "hidden": True,
                        }
                    ]
                }
            ),
            table(
                config={
                    "columns": [
                        {"field": "custom_fields.ticket_id", "exact_match": True}
                    ],
                    "filters": [{"value": 1}],
                }
            ),
            table(),
        ]
    )
    monkeypatch.setattr(view_scope, "list_scoped_track_views", loader)
    resolver = AsyncMock(return_value={"sale-type"})
    monkeypatch.setattr(listing, "_resolve_view_type_ids", resolver)
    for track, query in [
        (None, CODE),
        ("track", ""),
        ("track", "a" * 129),
        ("track", "a\nb"),
    ]:
        assert await listing._track_exact_field_matches(track, query) == []
    loader.assert_not_awaited()
    assert await listing._track_exact_field_matches("track", " " + CODE) == [
        {
            "$and": [
                {"context.type_id": {"$in": ["sale-type"]}},
                {"context.custom_fields.asset_tag": CODE},
            ]
        }
    ]
    resolver.assert_awaited_once()


async def test_scope_denial_precedes_lookup(monkeypatch):
    from app.services import entry_access_projection as access

    loader = AsyncMock()
    monkeypatch.setattr(listing, "_track_exact_field_matches", loader)
    monkeypatch.setattr(access, "candidate_query", AsyncMock(return_value=None))
    rows, summary = await listing.fetch_accessible_entries_page(
        "staff", track_id="track", q=CODE, native_exact_fields=True, include_total=True
    )
    assert rows == [] and summary["total"] == 0
    loader.assert_not_awaited()


async def test_match_only_inside_admitted_scope(monkeypatch):
    from app.services import entry_access_projection as access

    selection = AsyncMock(return_value=([], {}))
    match = {"context.custom_fields.asset_tag": CODE}
    monkeypatch.setattr(access, "select_page", selection)
    monkeypatch.setattr(
        access, "candidate_query", AsyncMock(return_value={"scope": "admitted"})
    )
    monkeypatch.setattr(
        listing, "_track_exact_field_matches", AsyncMock(return_value=[match])
    )
    await listing.fetch_accessible_entries_page(
        "staff",
        track_id="track",
        q=CODE,
        native_exact_fields=True,
        status="new",
        limit=7,
    )
    args = selection.await_args
    assert args.args[1]["$and"][:2] == [
        {"scope": "admitted"},
        {"context.status": "new"},
    ]
    assert args.args[1]["$and"][-1]["$or"][-1] == match
    assert args.kwargs["track_id"] == "track" and args.kwargs["limit"] == 7


@pytest.mark.parametrize(
    "native,kind,scope,extra",
    [
        (False, "human", "track:t", {}),
        (True, "agent", "track:t", {}),
        (True, "human", "workspace:w", {}),
        (True, "human", "track:t", {"attachment_kind": "any"}),
        (True, "connector", "track:t", {}),
    ],
)
async def test_exact_retrieval_excludes_non_staff_and_attachments(
    monkeypatch, native, kind, scope, extra
):
    from app.api.retrieve import _native_exact_field_hits
    from app.schemas.retrieve import RetrieveRequest

    fetch = AsyncMock()
    monkeypatch.setattr(listing, "fetch_accessible_entries_page", fetch)
    assert (
        await _native_exact_field_hits(
            SimpleNamespace(kind=kind, id="staff"),
            RetrieveRequest(scope=scope, query=CODE, **extra),
            native_user=native,
            k=10,
            top_n=3,
        )
        == []
    )
    fetch.assert_not_awaited()


async def test_exact_retrieval_keeps_type_filter_and_scope(monkeypatch):
    from app.api.retrieve import _native_exact_field_hits
    from app.schemas.retrieve import RetrieveRequest

    rows = [
        SimpleNamespace(id=i, track_id=t, type_id=k, title="Request")
        for i, t, k in [("one", "t", "sale"), ("two", "b", "sale"), ("other", "t", "x")]
    ]
    fetch = AsyncMock(return_value=(rows, {}))
    monkeypatch.setattr(listing, "fetch_accessible_entries_page", fetch)
    hits = await _native_exact_field_hits(
        SimpleNamespace(kind="human", id="staff"),
        RetrieveRequest(scope="track:t", query=CODE, filters={"entry_types": ["sale"]}),
        native_user=True,
        k=10,
        top_n=3,
    )
    assert [hit.entry_id for hit in hits] == ["one"]
    assert fetch.await_args.kwargs["exact_fields_only"]
    assert fetch.await_args.kwargs["native_exact_fields"]


async def test_no_implicit_exact_lookup(monkeypatch):
    from app.services import entry_access_projection as access

    loader = AsyncMock()
    monkeypatch.setattr(listing, "_track_exact_field_matches", loader)
    monkeypatch.setattr(access, "candidate_query", AsyncMock(return_value={}))
    monkeypatch.setattr(access, "select_page", AsyncMock(return_value=([], {})))
    await listing.fetch_accessible_entries_page("actor", track_id="track", q=CODE)
    loader.assert_not_awaited()


async def test_distinct_app_view_columns_use_literal_exact_strings(monkeypatch):
    from app.services.operational_model_compile import materialize_view_config_from_spec

    schemas = [
        ("logistics", "asset_tag", "Site/Crate 12-A"),
        ("facilities", "job_number", "case.0093"),
    ]
    tables = {}
    types = {}
    for track_id, field, _ in schemas:
        config = materialize_view_config_from_spec(
            {
                "view_type": "table",
                "config": {
                    "columns": [
                        {"field": f"custom_fields.{field}", "exact_match": True},
                        {"field": "custom_fields.unconfigured_reference"},
                        {
                            "field": "custom_fields.private_token",
                            "visible": False,
                            "exact_match": True,
                        },
                        {"field": "custom_fields.other.nested", "exact_match": True},
                    ]
                },
            }
        )
        view = table(track_id=track_id, config=config)
        tables[track_id] = [view]
        types[track_id] = {"type-" + track_id}

    async def list_views(track_id, *, allowed_app_states):
        return tables[track_id]

    async def type_ids(view):
        return types[view.track_id]

    monkeypatch.setattr(view_scope, "list_scoped_track_views", list_views)
    monkeypatch.setattr(listing, "_resolve_view_type_ids", type_ids)

    for track_id, field, term in schemas:
        assert await listing._track_exact_field_matches(track_id, term) == [
            {
                "$and": [
                    {"context.type_id": {"$in": ["type-" + track_id]}},
                    {"context.custom_fields." + field: term},
                ]
            }
        ]
