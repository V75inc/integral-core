"""Approved one-call scaffold plans preserve the existing batch authority."""

from types import SimpleNamespace

import pytest

from app.agentive.staging import _reset_for_tests, is_batch_open, open_batch
from app.agentive.tooling import scaffold_build
from app.agentive.tooling.dispatch import ToolResult


@pytest.fixture(autouse=True)
def _reset_batch():
    _reset_for_tests()
    yield
    _reset_for_tests()


@pytest.fixture
def approved(monkeypatch):
    thread = SimpleNamespace(
        user_id="user-1",
        design_proposed={
            "approved": True,
            "summary": "Bicycle repair app",
            "proposal": "Bicycle Repair Management with Customers and Repair Jobs tracks.",
        },
    )

    async def affirmed(_session_id):
        return True

    async def get_thread(_session_id):
        return thread

    monkeypatch.setattr(scaffold_build, "design_chat_affirmed_for_build", affirmed)
    monkeypatch.setattr(scaffold_build, "get_thread_by_session", get_thread)
    return thread


def _operations():
    return [
        {
            "tool": "integral_create_app",
            "args": {
                "name": "Bicycle Repair Management",
                "description": "Coordinates customer bookings and bicycle repair work.",
            },
        },
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Customers",
                "description": "Stores customer contact details for coordinating repair bookings.",
                "app_id": "{{app.id}}",
                "entry_types": [
                    {"name": "Customer", "fields": [{"key": "name", "type": "text"}]}
                ],
            },
        },
    ]


@pytest.mark.parametrize("title_enabled", [True, False])
def test_generated_table_includes_enabled_record_title(title_enabled):
    operations = scaffold_build._expand_track(
        {
            "name": "Tasks",
            "entry_types": [
                {
                    "name": "Task",
                    "base_fields": {"title": {"enabled": title_enabled}},
                    "fields": [{"key": "status", "type": "text"}],
                }
            ],
            "views": [{"type": "table", "name": "Task List"}],
        }
    )
    expected = (["title"] if title_enabled else []) + ["custom_fields.status"]
    assert operations[1][1]["config"]["columns"] == expected


def test_default_scaffold_table_keeps_title_even_with_planner_columns():
    operations = scaffold_build._expand_track(
        {
            "name": "Tasks",
            "fields": [{"key": "status", "type": "text"}],
            "views": [
                {
                    "name": "Task List",
                    "is_default": True,
                    "config": {"columns": [{"field": "custom_fields.status"}]},
                },
                {
                    "name": "Status Summary",
                    "config": {"columns": ["custom_fields.status"]},
                },
            ],
        }
    )
    scaffold_build._ensure_scaffold_default_table_identity(operations)
    assert operations[1][1]["config"]["columns"] == [
        "title",
        {"field": "custom_fields.status"},
    ]
    assert operations[2][1]["config"]["columns"] == ["custom_fields.status"]


def test_scaffold_plan_expands_wiki_parent_binding():
    operations = scaffold_build._expand_track(
        {
            "name": "Pages",
            "entry_types": [
                {
                    "name": "Page",
                    "fields": [{"key": "parent_page", "type": "relation"}],
                }
            ],
            "views": [{"name": "Wiki", "type": "wiki", "parent_field": "parent_page"}],
        }
    )
    assert operations[1][0] == "integral_save_view"
    assert operations[1][1]["view_type"] == "wiki"
    assert operations[1][1]["config"]["parent_field"] == "parent_page"


@pytest.mark.asyncio
async def test_applied_design_cannot_build_again(approved):
    approved.design_proposed["build_receipt"] = {"batch_token": "already-applied"}
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "design_already_applied"
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_partially_applied_design_cannot_create_duplicate_app(approved):
    approved.design_proposed["partial_build"] = {"batch_token": "partial-1"}
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "partial_build_requires_repair"
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_design_only_turn_refuses_library_write_before_staging():
    from app.agentive.tooling.dispatch import (
        clear_proposal_only_guard,
        dispatch_tool,
        set_proposal_only_guard,
    )

    set_proposal_only_guard("design-only-session")
    try:
        result = await dispatch_tool(
            "integral_author_model",
            {"name": "Premature library model"},
            principal_id="user-1",
            scope="workspace-1",
            session_id="design-only-session",
        )
        assert result.error_code == "design_proposal_only"
        assert not is_batch_open("user-1", "design-only-session")
    finally:
        clear_proposal_only_guard("design-only-session")


def test_explicit_no_save_intent_is_detected_without_matching_budget_language():
    from app.api.ai_chat import _is_explicit_no_workspace_write_request

    assert _is_explicit_no_workspace_write_request(
        "Draft this privately; no saving or record creation."
    )
    assert _is_explicit_no_workspace_write_request(
        "Please do not save anything; keep it in chat only."
    )
    assert not _is_explicit_no_workspace_write_request(
        "I have no budget for this test."
    )


@pytest.mark.asyncio
async def test_explicit_no_save_guard_refuses_staging_tools():
    from app.agentive.tooling.dispatch import (
        clear_no_workspace_write_guard,
        dispatch_tool,
        set_no_workspace_write_guard,
    )

    set_no_workspace_write_guard("no-save-session")
    try:
        result = await dispatch_tool(
            "integral_create_entry",
            {"title": "Must not stage"},
            principal_id="user-1",
            scope="workspace-1",
            session_id="no-save-session",
        )
        assert result.error_code == "user_no_workspace_writes"
        assert not is_batch_open("user-1", "no-save-session")
    finally:
        clear_no_workspace_write_guard("no-save-session")


@pytest.mark.asyncio
async def test_requires_approved_design_before_staging(monkeypatch):
    async def not_affirmed(_session_id):
        return False

    monkeypatch.setattr(scaffold_build, "design_chat_affirmed_for_build", not_affirmed)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "design_approval_required"
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_rejects_unapproved_names_and_scope_args(approved):
    wrong_name = _operations()
    wrong_name[1]["args"]["name"] = "Invoices"
    result = await scaffold_build.build_approved_design(
        {"operations": wrong_name},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "plan_differs_from_design"

    scope_args = _operations()
    scope_args[0]["args"]["workspace_id"] = "other"
    result = await scaffold_build.build_approved_design(
        {"operations": scope_args},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "invalid_scaffold_plan"
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_detached_library_model_in_plan_gets_actionable_refusal(approved):
    operations = _operations()
    operations[1]["tool"] = "integral_author_model"
    result = await scaffold_build.build_approved_design(
        {"operations": operations},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "invalid_scaffold_plan"
    assert "integral_author_model" in result.message
    assert "integral_create_app_track" in result.message
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_rejects_missing_fields_promised_in_saved_design(approved):
    from app.agentive.tooling import scaffold_build

    approved.design_proposed["acceptance_assertions"] = [
        "Customers track with fields: Registration, Service Due Date (date), Notes"
    ]
    operations = _operations()
    operations[1]["args"]["fields"] = [
        {"key": "registration", "name": "Registration", "type": "text"}
    ]
    result = await scaffold_build.build_approved_design(
        {"operations": operations},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "plan_differs_from_design"
    assert "service due date" in result.message
    assert "notes" in result.message
    assert not is_batch_open("user-1", "thread-1")


def test_markdown_proposal_fields_are_approval_requirements():
    from app.agentive.tooling.scaffold_build import _approved_field_requirements

    marker = {
        "proposal": "### 1. Cars Track\n- **Fields:**\n  - Registration Number (text)\n  - Next Service Date (date)\n- **Views:**\n  - Table (all cars)\n### 2. Customers Track\n- **Fields:**\n  - Email (text)"
    }
    assert _approved_field_requirements(marker) == {
        "cars": {"registration number", "next service date"},
        "customers": {"email"},
    }

    extension = {
        "proposal": "**App:** Car Rental Manager\n**New Track:** Wiki\n"
        "- **Entry Type:** Wiki Page\n  - **Fields:**\n"
        "    - Title (text)\n    - Body (markdown)\n"
        "    - Parent Page (relation)\n- **Views:** Wiki"
    }
    assert _approved_field_requirements(extension) == {
        "wiki": {"title", "body", "parent page"}
    }


def test_inline_views_heading_is_not_mistaken_for_approved_field():
    from app.agentive.tooling.scaffold_build import _approved_field_requirements

    marker = {
        "proposal": "### 1. Customers\n- **Fields:**\n  - Name (text)\n- **Views:** Table (all customers)\n### 2. Jobs\n- **Fields:**\n  - Status (select)"
    }
    assert _approved_field_requirements(marker) == {
        "customers": {"name"},
        "jobs": {"status"},
    }

    plain = {
        "proposal": "### 1. Vehicles\n- Fields:\n  - Registration Number (text)\n  - Next Service Date (date)\n- Views:\n  - Table (all vehicles)"
    }
    assert _approved_field_requirements(plain) == {
        "vehicles": {"registration number", "next service date"}
    }

    compressed_assertion = {
        "acceptance_assertions": [
            "Cars track with fields: last/next service, rental start/end"
        ],
        "proposal": "### 1. Cars Track\n- **Fields:**\n  - Last Service Date (date)\n  - Next Service Due (date)\n  - Rental Start Date (date)\n  - Rental End Date (date)",
    }
    assert _approved_field_requirements(compressed_assertion)["cars"] == {
        "last service date",
        "next service due",
        "rental start date",
        "rental end date",
    }


def test_labelled_seed_text_becomes_fields_and_named_relation_refs():
    from app.agentive.tooling.scaffold_build import _structured_seed

    tracks = {
        "{{track.id:Rentals}}": [
            {"key": "vehicle", "name": "Vehicle", "type": "relation"},
            {"key": "status", "name": "Status", "type": "select"},
        ]
    }
    entry = _structured_seed(
        {
            "track_id": "{{track.id:Rentals}}",
            "title": "Rental for Honda Civic",
            "text": "Vehicle: Honda Civic\nStatus: Active",
        },
        tracks,
        {"honda civic": "Honda Civic"},
    )
    assert entry["fields"] == {
        "vehicle": "{{entry.id:Honda Civic}}",
        "status": "Active",
    }
    assert "text" not in entry

    with pytest.raises(ValueError, match="does not match a declared field"):
        _structured_seed(
            {"track_id": "{{track.id:Rentals}}", "text": "Vehicle Honda Civic"},
            tracks,
            {"honda civic": "Honda Civic"},
        )

    titled = _structured_seed(
        {
            "track_id": "{{track.id:Rentals}}",
            "text": "Berghotel Grosse Scheidegg",
        },
        tracks,
        {},
    )
    assert titled["title"] == "Berghotel Grosse Scheidegg"
    assert "text" not in titled
    assert "fields" not in titled

    explicit_title = _structured_seed(
        {"track_id": "{{track.id:Rentals}}", "title": "Named record", "fields": {}},
        tracks,
        {},
    )
    assert explicit_title["title"] == "Named record"
    assert explicit_title["fields"] == {}
    with pytest.raises(ValueError, match="needs structured fields"):
        _structured_seed({"track_id": "{{track.id:Rentals}}"}, tracks, {})

    with pytest.raises(ValueError, match="use a relation field"):
        _structured_seed(
            {"track_id": "{{track.id:Jobs}}", "text": "Assigned Technician: Alice"},
            {
                "{{track.id:Jobs}}": [
                    {
                        "key": "assigned_technician",
                        "name": "Assigned Technician",
                        "type": "member",
                    }
                ]
            },
            {"alice": "Alice"},
        )


def test_oversized_repeated_plan_coalesces_without_losing_seed_refinement():
    from app.agentive.tooling.scaffold_build import _coalesce_plan_operations

    view = {
        "tool": "integral_save_view",
        "args": {"track_id": "{{track.id:Cars}}", "name": "Cars Table"},
    }
    first = {
        "tool": "integral_create_entry",
        "args": {
            "track_id": "{{track.id:Cars}}",
            "title": "Toyota Camry",
            "fields": {"status": "Rented"},
        },
    }
    refined = {
        "tool": "integral_create_entry",
        "args": {
            "track_id": "{{track.id:Cars}}",
            "title": "Toyota Camry",
            "fields": {"status": "Rented", "current_renter": "{{entry.id:John Doe}}"},
        },
    }
    result = _coalesce_plan_operations([view] * 90 + [first, refined])
    assert result == [view, refined]

    conflict = {
        **refined,
        "args": {**refined["args"], "fields": {"status": "Available"}},
    }
    with pytest.raises(ValueError, match="Conflicting seed fields"):
        _coalesce_plan_operations([first, conflict])


@pytest.mark.asyncio
@pytest.mark.parametrize("with_blueprint", [False, True])
async def test_stages_and_commits_once_with_bound_identity(
    approved, monkeypatch, with_blueprint
):
    from app.agentive.tooling import dispatch

    calls = []
    home = {
        "introduction": "Keep customer records for the bicycle workshop.",
        "steps": ["Add new repair customers in Customers."],
    }
    if with_blueprint:
        approved.design_proposed["blueprint"] = {
            "app": {
                "id": "app.bicycle",
                "name": "Bicycle Repair Management",
                "home": home,
            },
            "tracks": [
                {
                    "id": "track.customers",
                    "name": "Customers",
                    "entry_types": [
                        {
                            "id": "et.customer",
                            "name": "Customer",
                            "fields": [
                                {
                                    "id": "field.name",
                                    "key": "name",
                                    "name": "Name",
                                    "type": "text",
                                }
                            ],
                        }
                    ],
                }
            ],
        }

    async def stage(tool, args, **context):
        calls.append((tool, args, context))
        return ToolResult(data={"batched": True})

    async def commit(name, args, **context):
        calls.append((name, args, context))
        return ToolResult(
            data={
                "_kind": "batch_applied",
                "applied": True,
                "token": "batch-1",
                "execute_result": {"completed": 2, "total": 2, "results": []},
            }
        )

    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", commit)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id="interaction-1",
    )

    assert [call[0] for call in calls] == [
        "integral_create_app",
        "integral_create_app_track",
        "integral_commit_batch",
    ]
    assert calls[0][1]["initial_home"] == (
        home
        if with_blueprint
        else {
            "layout": "quick_start",
            "introduction": "Coordinates customer bookings and bicycle repair work.",
            "steps": ["Open Customers to work with its records."],
            "track_shortcuts": ["Customers"],
        }
    )
    assert all(call[2]["principal_id"] == "user-1" for call in calls)
    assert all(call[2]["scope"] == "workspace-1" for call in calls)
    assert {
        key: result.data[key]
        for key in ("_kind", "applied", "batch_token", "completed", "total")
    } == {
        "_kind": "batch_applied",
        "applied": True,
        "batch_token": "batch-1",
        "completed": 2,
        "total": 2,
    }
    assert {"design_id", "design_revision", "execution_receipt_id"} <= set(result.data)
    assert result.data["next"].startswith("Call integral_verify_build now")


@pytest.mark.asyncio
async def test_approved_existing_app_wiki_builds_without_duplicate_or_second_approval(
    approved, monkeypatch
):
    from app.agentive.tooling import dispatch
    from app.models.nodes import App
    from app.services import permissions

    approved.design_proposed["proposal"] = (
        "Add Wiki track with Wiki Page fields Title, Body, Parent Page and a Wiki "
        "view to Car Rental Manager. No demo entries."
    )

    async def get_app(_app_id):
        return SimpleNamespace(name="Car Rental Manager", workspace_id="workspace-1")

    async def can_admin(_user_id, _app_id):
        return True

    seen = []

    async def stage(tool, args, **_context):
        seen.append((tool, args))
        return ToolResult(data={"batched": True})

    async def commit(name, args, **context):
        seen.append((name, args, context))
        return ToolResult(data={"_kind": "batch_applied", "applied": True})

    monkeypatch.setattr(App, "get", get_app)
    monkeypatch.setattr(permissions, "can_admin_app", can_admin)
    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", commit)
    operations = [
        {
            "tool": "integral_create_app_track",
            "args": {
                "app_id": "n.WorkspaceApp.existing",
                "track_name": "Wiki",
                "description": "Organizes operational knowledge as linked pages for the rental team.",
                "entry_types": [
                    {
                        "name": "Wiki Page",
                        "fields": [
                            {"key": "title", "name": "Title", "type": "text"},
                            {"key": "body", "name": "Body", "type": "markdown"},
                            {
                                "key": "parent_page",
                                "name": "Parent Page",
                                "type": "relation",
                                "relation": {
                                    "target": "entry",
                                    "target_entry_types": ["Wiki Page"],
                                },
                            },
                        ],
                    }
                ],
            },
        },
        {
            "tool": "integral_save_view",
            "args": {
                "track_id": "{{track.id:Wiki}}",
                "view_name": "Wiki",
                "view_type": "wiki",
                "field_mapping": {"parent": "parent_page"},
            },
        },
    ]
    result = await scaffold_build.build_approved_design(
        {"target_app_id": "n.WorkspaceApp.existing", "operations": operations},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.data["applied"] is True
    assert [call[0] for call in seen] == [
        "integral_create_app_track",
        "integral_save_view",
        "integral_commit_batch",
    ]
    assert seen[0][1]["name"] == "Wiki"
    assert seen[1][1]["config"]["parent_field"] == "parent_page"
    assert seen[-1][1]["allow_empty"] is True
    assert seen[-1][2]["approved_extension"] is True


@pytest.mark.asyncio
async def test_existing_app_extension_rejects_symbolic_target_before_lookup(
    approved, monkeypatch
):
    approved.design_proposed["proposal"] = "Add Wiki track to Car Rental Manager."
    operations = [
        {
            "tool": "integral_create_app_track",
            "args": {
                "app_id": "{{app.id}}",
                "name": "Wiki",
                "entry_types": [
                    {
                        "name": "Wiki Page",
                        "fields": [{"key": "body", "type": "markdown"}],
                    }
                ],
            },
        }
    ]
    result = await scaffold_build.build_approved_design(
        {"operations": operations},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "invalid_scaffold_plan"
    assert "real app_id" in result.message
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_existing_app_design_cannot_create_duplicate_app(approved):
    approved.design_proposed["summary"] = "Add Wiki track to Car Rental Manager"
    approved.design_proposed["proposal"] = (
        "**App:** Car Rental Manager\n**New Track:** Wiki\n"
        "Wiki Page fields and Wiki view."
    )
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "plan_differs_from_design"
    assert "do not create another App" in result.message
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_existing_app_design_rejects_different_target_id(approved):
    approved.design_proposed["target_app_id"] = "n.WorkspaceApp.approved"
    result = await scaffold_build.build_approved_design(
        {
            "operations": [
                {
                    "tool": "integral_create_app_track",
                    "args": {"app_id": "n.WorkspaceApp.other", "name": "Customers"},
                }
            ]
        },
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "plan_differs_from_design"
    assert "target differs" in result.message


def test_negated_wiki_and_short_names_do_not_authorize_writes():
    assert not scaffold_build._positively_requested("no wiki view", "wiki")
    assert not scaffold_build._positively_requested("without a dashboard", "dashboard")
    assert scaffold_build._positively_requested("add a wiki view", "wiki")
    assert scaffold_build._name_in_proposal("Cars", "track the cars fleet")
    assert not scaffold_build._name_in_proposal("car", "the card catalog")


def test_named_seed_blocks_invented_example_rows():
    proposal = (
        "Bicycle Repair Management with a Customers track. "
        "Include one customer titled Lark. No other entries."
    )
    assert scaffold_build._named_seed_titles(proposal) == ["Lark"]
    assert scaffold_build._explicitly_empty_design(proposal)
    assert scaffold_build._explicitly_empty_design("Leave the track empty.")
    assert not scaffold_build._explicitly_empty_design("Add a Customers track.")


@pytest.mark.asyncio
async def test_missing_titled_seed_rejects_before_writes(approved):
    approved.design_proposed["proposal"] = (
        "Bicycle Repair Management with a Customers track. "
        "Include one customer titled Lark."
    )
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "plan_differs_from_design"
    assert "Lark" in result.message
    assert not is_batch_open("user-1", "thread-1")


def test_wiki_plan_requires_view_and_relation_binding():
    fields = {"{{track.id:Wiki}}": [{"key": "parent_page", "type": "text"}]}
    assert "relation field" in scaffold_build._plan_binding_error(
        [
            (
                "integral_save_view",
                {
                    "track_id": "{{track.id:Wiki}}",
                    "view_type": "wiki",
                    "config": {"parent_field": "parent_page"},
                },
            )
        ],
        fields,
        "Wiki view",
    )
    assert "missing" in scaffold_build._plan_binding_error([], fields, "Wiki view")


def test_live_wiki_shorthand_compiles_to_published_view_and_relation_args():
    track = scaffold_build._approved_plan_item(
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Wiki",
                "entry_types": [
                    {
                        "name": "Wiki Page",
                        "fields": [
                            {
                                "key": "parent_page",
                                "type": "relation",
                                "relation": {
                                    "mode": "anchor",
                                    "to_entry_type": "Wiki Page",
                                },
                            }
                        ],
                    }
                ],
            },
        }
    )
    assert track["args"]["entry_types"][0]["fields"][0]["relation"] == {
        "mode": "anchor",
        "to_entry_type": "Wiki Page",
    }
    view = scaffold_build._approved_plan_item(
        {
            "tool": "integral_save_view",
            "args": {
                "config": {
                    "name": "Wiki",
                    "type": "wiki",
                    "track_hint": "Wiki",
                    "parent_field": "parent_page",
                    "title_field": "title",
                    "body_field": "body",
                }
            },
        },
        only_track_name="Wiki",
    )
    assert view["args"] == {
        "name": "Wiki",
        "view_type": "wiki",
        "track_id": "{{track.id:Wiki}}",
        "config": {
            "parent_field": "parent_page",
            "title_field": "title",
            "body_field": "body",
        },
    }


def test_annotate_plan_marks_sibling_track_relations_cross_track():
    """Expenses→Business across tracks must name target_track_types."""
    ops = [
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Businesses",
                "entry_types": [{"name": "Business", "fields": []}],
            },
        },
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Expenses",
                "entry_types": [
                    {
                        "name": "Expense",
                        "fields": [
                            {
                                "key": "business",
                                "type": "relation",
                                "relation": {
                                    "target": "entry",
                                    "target_entry_types": ["Business"],
                                    "allow_cross_track": False,
                                },
                            }
                        ],
                    }
                ],
            },
        },
    ]
    out = scaffold_build._annotate_plan_cross_track_relations(ops)
    relation = out[1]["args"]["entry_types"][0]["fields"][0]["relation"]
    assert relation["allow_cross_track"] is True
    assert relation["target_track_types"] == ["Businesses"]


def test_annotate_plan_resolves_single_entry_type_track_name_shorthand():
    ops = [
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Equipment",
                "entry_types": [{"key": "equipment_item", "name": "Equipment Item"}],
            },
        },
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Loans",
                "entry_types": [
                    {
                        "name": "Loan",
                        "fields": [
                            {
                                "key": "equipment",
                                "type": "relation",
                                "relation": {
                                    "target": "entry",
                                    "target_entry_types": ["Equipment"],
                                },
                            }
                        ],
                    }
                ],
            },
        },
    ]

    out = scaffold_build._annotate_plan_cross_track_relations(ops)
    relation = out[1]["args"]["entry_types"][0]["fields"][0]["relation"]
    assert relation["target_entry_types"] == ["Equipment Item"]
    assert relation["target_track_types"] == ["Equipment"]
    assert relation["allow_cross_track"] is True


def test_annotate_plan_normalizes_entry_type_keys_in_target_track_types():
    """Models sometimes put an EntryType key in the track-type slot."""
    ops = [
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Equipment",
                "entry_types": [{"key": "equipment_item", "name": "Equipment Item"}],
            },
        },
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Loans",
                "entry_types": [
                    {
                        "name": "Loan",
                        "fields": [
                            {
                                "key": "equipment",
                                "type": "relation",
                                "relation": {
                                    "target": "entry",
                                    "target_track_types": ["equipment_item"],
                                },
                            }
                        ],
                    }
                ],
            },
        },
    ]

    out = scaffold_build._annotate_plan_cross_track_relations(ops)
    relation = out[1]["args"]["entry_types"][0]["fields"][0]["relation"]
    assert relation["target_entry_types"] == ["Equipment Item"]
    assert relation["target_track_types"] == ["Equipment"]
    assert relation["allow_cross_track"] is True


def test_annotate_plan_resolves_track_id_reference_to_relation_track_type():
    """A concrete batch Track reference is not a runtime track type key."""
    ops = [
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Equipment",
                "entry_types": [{"key": "equipment_item", "name": "Equipment Item"}],
            },
        },
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Loans",
                "entry_types": [
                    {
                        "name": "Loan Record",
                        "fields": [
                            {
                                "key": "equipment",
                                "type": "relation",
                                "relation": {
                                    "target": "entry",
                                    "target_track_types": ["{{track.id:Equipment}}"],
                                    "target_entry_types": ["Equipment Item"],
                                },
                            }
                        ],
                    }
                ],
            },
        },
    ]

    out = scaffold_build._annotate_plan_cross_track_relations(ops)
    relation = out[1]["args"]["entry_types"][0]["fields"][0]["relation"]
    assert relation["target_track_types"] == ["Equipment"]
    assert relation["target_entry_types"] == ["Equipment Item"]
    assert relation["allow_cross_track"] is True


def test_observed_wiki_parent_and_hierarchy_shorthand_compiles():
    """The live build's first two plans used these shapes and were rejected."""
    track = scaffold_build._approved_plan_item(
        {
            "tool": "integral_create_app_track",
            "args": {
                "name": "Wiki",
                "entry_types": [
                    {
                        "name": "Wiki Page",
                        "fields": [
                            {
                                "key": "parent_page",
                                "type": "relation",
                                "relation": {
                                    "mode": "parent",
                                    "track": "self",
                                    "entry_type": "Wiki Page",
                                },
                            }
                        ],
                    }
                ],
            },
        }
    )
    assert track["args"]["entry_types"][0]["fields"][0]["relation"] == {
        "target": "entry",
        "target_entry_types": ["Wiki Page"],
        "allow_cross_track": False,
        "many": False,
    }
    view = scaffold_build._approved_plan_item(
        {
            "tool": "integral_save_view",
            "args": {
                "config": {
                    "name": "Wiki",
                    "type": "wiki",
                    "hierarchy_field": "parent_page",
                    "title_field": "title",
                    "body_field": "body",
                }
            },
        },
        only_track_name="Wiki",
    )
    assert view["args"]["view_type"] == "wiki"
    assert view["args"]["config"]["parent_field"] == "parent_page"
    assert "hierarchy_field" not in view["args"]["config"]


@pytest.mark.asyncio
async def test_empty_preparatory_batch_is_accepted(approved, monkeypatch):
    from app.agentive.tooling import dispatch

    await open_batch(user_id="user-1", session_id="thread-1")

    async def stage(_tool, _args, **_context):
        return ToolResult(data={"batched": True})

    async def commit(_name, _args, **_context):
        return ToolResult(
            data={
                "_kind": "batch_applied",
                "applied": True,
                "execute_result": {"completed": 2, "total": 2},
            }
        )

    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", commit)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.data["applied"] is True


def test_design_shorthand_compiles_to_bound_schema_views_and_dashboard_filters():
    from app.agentive.tooling.scaffold_build import (
        _dashboard_from_date_views,
        _expand_track,
        _normalize_dashboard,
        _normalize_view,
    )
    from app.services.relative_date_filters import normalize_relative_date

    expanded = _expand_track(
        {
            "name": "Deliverables",
            "app_id": "{{app.id}}",
            "fields": [
                {
                    "key": "status",
                    "name": "Status",
                    "type": "select",
                    "enum": ["Open", "Done"],
                },
                {"key": "due_date", "name": "Due date", "type": "date"},
            ],
            "views": [
                {"name": "All Deliverables", "type": "table"},
                {"name": "Due dates", "type": "calendar", "date_field": "due_date"},
            ],
        }
    )
    assert expanded[0][1]["entry_types"][0]["fields"][1]["key"] == "due_date"
    assert expanded[1][1]["config"]["columns"] == [
        "title",
        "custom_fields.status",
        "custom_fields.due_date",
    ]
    assert expanded[2][1]["config"]["calendar_mapping"] == {
        "dateField": "custom_fields.due_date"
    }

    dashboard = _normalize_dashboard(
        normalize_relative_date(
            {
                "widgets": [
                    {
                        "name": "Overdue",
                        "type": "list",
                        "track_id": "{{track.id:Deliverables}}",
                        "filters": {"due_date": {"$lt": "{{now}}"}},
                    }
                ]
            }
        )
    )
    widget = dashboard["widgets"][0]
    assert widget["type"] == "recent_entries"
    assert widget["data_source"]["filters"] == [
        {
            "field": "custom_fields.due_date",
            "op": "lt",
            "value": {"relative_date_days": 0},
        }
    ]

    excluded = _normalize_dashboard(
        {
            "widgets": [
                {
                    "type": "recent_entries",
                    "title": "Open jobs",
                    "data_source": {
                        "filters": [
                            {
                                "field": "custom_fields.status",
                                "op": "not_in",
                                "value": ["Completed", "Cancelled"],
                            }
                        ]
                    },
                }
            ]
        }
    )
    assert excluded["widgets"][0]["data_source"]["filters"] == [
        {"field": "custom_fields.status", "op": "neq", "value": "Completed"},
        {"field": "custom_fields.status", "op": "neq", "value": "Cancelled"},
    ]

    view = _normalize_view(
        {
            "track_id": "{{track.id:Deliverables}}",
            "name": "Overdue Deliverables",
            "config": {
                "filter": [
                    {
                        "field": "custom_fields.due_date",
                        "op": "lt",
                        "value": {"relative_date_days": 0},
                    }
                ]
            },
        }
    )
    assert view["config"]["filters"][0]["operator"] == "lt"
    generated = _dashboard_from_date_views(
        [("integral_save_view", view)], "Consulting Practice Management App"
    )
    assert generated["widgets"][0]["data_source"]["filters"][0]["op"] == "lt"

    symbolic = _normalize_view(
        {
            "config": {
                "filter": [
                    {
                        "field": "custom_fields.due_date",
                        "operator": ">=",
                        "value": "2026-09-22",
                    }
                ]
            }
        }
    )
    assert symbolic["config"]["filters"][0]["operator"] == "gte"
    generated_symbolic = _dashboard_from_date_views(
        [
            (
                "integral_save_view",
                {
                    **symbolic,
                    "name": "Upcoming Deliverables",
                    "track_id": "{{track.id:Deliverables}}",
                },
            )
        ],
        "Consulting Practice Management App",
    )
    from app.schemas.dashboards import DataSourceSpec

    parsed = DataSourceSpec.model_validate(
        generated_symbolic["widgets"][0]["data_source"]
    )
    assert parsed.filters[0].op == "gte"


@pytest.mark.asyncio
async def test_redundant_terminal_commit_is_absorbed(approved, monkeypatch):
    from app.agentive.tooling import dispatch

    seen = []

    async def stage(tool, args, **context):
        seen.append(tool)
        return ToolResult(data={"batched": True})

    async def commit(*args, **kwargs):
        return ToolResult(data={"_kind": "batch_applied", "applied": True})

    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", commit)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations() + [{"tool": "integral_commit_batch", "args": {}}]},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.data["applied"] is True
    assert "integral_commit_batch" not in seen


@pytest.mark.asyncio
async def test_ordering_metadata_does_not_block_real_reference_validation(
    approved, monkeypatch
):
    from app.agentive.tooling import dispatch

    async def stage(*args, **kwargs):
        return ToolResult(data={"batched": True})

    async def commit(*args, **kwargs):
        return ToolResult(data={"_kind": "batch_applied", "applied": True})

    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", commit)
    operations = _operations()
    operations[1]["depends_on"] = ["{{app.id}}"]
    result = await scaffold_build.build_approved_design(
        {"operations": operations},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.data["applied"] is True


@pytest.mark.asyncio
async def test_partial_batch_is_error_with_recovery_receipt(approved, monkeypatch):
    from app.agentive.tooling import dispatch

    async def stage(*args, **kwargs):
        return ToolResult(data={"batched": True})

    async def commit(*args, **kwargs):
        return ToolResult(
            data={
                "_kind": "batch_apply_failed",
                "applied": False,
                "token": "partial-1",
                "execute_result": {
                    "error_code": "batch_partial_failure",
                    "message": "step 3 failed",
                    "completed": 2,
                    "total": 3,
                    "results": [
                        {"kind": "create_dashboard", "result": {"error": True}}
                    ],
                },
            }
        )

    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", commit)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.is_error
    assert result.error_code == "batch_partial_failure"
    assert result.data["batch_token"] == "partial-1"
    assert result.data["failed_step"]["kind"] == "create_dashboard"


@pytest.mark.asyncio
async def test_stage_failure_discards_unapplied_batch(approved, monkeypatch):
    from app.agentive.tooling import dispatch

    repair = {"next_tool": "integral_create_app_track"}

    async def stage(tool, _args, **_context):
        if tool == "integral_create_app_track":
            return ToolResult(
                is_error=True,
                error_code="invalid_arguments",
                message="Bad fields",
                **repair,
            )
        return ToolResult(data={"batched": True})

    monkeypatch.setattr(dispatch, "dispatch_tool", stage)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "scaffold_plan_validation_failed"
    assert not is_batch_open("user-1", "thread-1")

    repair = {}
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "scaffold_plan_validation_failed"
    assert not is_batch_open("user-1", "thread-1")


def test_seed_track_hint_binds_the_planned_track():
    from app.agentive.tooling.scaffold_build import _approved_plan_item

    item = _approved_plan_item(
        {
            "tool": "integral_create_entry",
            "args": {
                "title": "Lark",
                "track_hint": "Skiffs",
                "fields": {"status": "available"},
            },
        }
    )
    assert item["args"]["track_id"] == "{{track.id:Skiffs}}"
    assert "track_hint" not in item["args"]


def test_omitted_views_do_not_invent_a_table_or_calendar():
    from app.agentive.batch_validation import materialize_scaffold_defaults
    from app.agentive.tooling.scaffold_build import _expand_track

    expanded = _expand_track(
        {
            "name": "Items",
            "entry_types": [
                {
                    "name": "Item",
                    "fields": [{"key": "due", "type": "date"}],
                }
            ],
        }
    )
    assert [tool for tool, _params in expanded] == ["integral_create_app_track"]

    ops = [
        {
            "kind": "create_app_track",
            "payload": {
                "name": "Items",
                "entry_types": [
                    {
                        "name": "Item",
                        "fields": [{"key": "due", "type": "date"}],
                    }
                ],
            },
        }
    ]
    materialize_scaffold_defaults(ops, allow_empty=True)
    assert [op.get("kind") for op in ops] == ["create_app_track"]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["blessed", "consumed"])
async def test_partial_design_resumes_original_cursor(approved, monkeypatch, state):
    from app.agentive import staging
    from app.agentive.services import staging_apply
    from app.services import chat_threads

    approved.design_proposed["partial_build"] = {"batch_token": "original"}
    staged = SimpleNamespace(
        token="original",
        kind="batch",
        user_id="user-1",
        session_id="thread-1",
        workspace_id="workspace-1",
        state=state,
        payload={"operations": [{}, {}]},
        progress={
            "completed": 2,
            "results": [{"kind": "create_app"}, {"kind": "create_track"}],
        },
    )
    calls = []

    async def load(token):
        assert token == "original"
        return staged

    async def apply(**kwargs):
        calls.append(kwargs["token"])
        return {"consumed": True, "execute_result": staged.progress}

    async def receipt(**kwargs):
        assert kwargs["batch_token"] == "original"
        return {"id": "receipt", "design_id": "design", "design_revision": 1}

    monkeypatch.setattr(staging, "get_token", load)
    monkeypatch.setattr(staging_apply, "execute_blessed_change", apply)
    monkeypatch.setattr(chat_threads, "record_design_build_receipt", receipt)
    result = await scaffold_build.build_approved_design(
        {"operations": _operations()},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert not result.is_error
    assert result.data["execution_receipt_id"] == "receipt"
    assert calls == (["original"] if state == "blessed" else [])
    assert not is_batch_open("user-1", "thread-1")


@pytest.mark.asyncio
async def test_partial_design_cannot_resume_foreign_batch(approved, monkeypatch):
    from app.agentive import staging

    approved.design_proposed["partial_build"] = {"batch_token": "foreign"}

    async def load(token):
        return SimpleNamespace(
            kind="batch", user_id="other-user", session_id="thread-1"
        )

    monkeypatch.setattr(staging, "get_token", load)
    result = await scaffold_build.build_approved_design(
        {},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "partial_build_requires_repair"


@pytest.mark.asyncio
async def test_legacy_open_decision_requires_clarification_before_plan_repair(approved):
    import copy

    question = "Should updates also change project status?"
    approved.design_proposed["blueprint"] = {
        "open_decisions": [{"id": "q.filing", "question": question}]
    }
    before = copy.deepcopy(approved.design_proposed)
    result = await scaffold_build.build_approved_design(
        {"operations": []},
        principal_id="user-1",
        scope="workspace-1",
        session_id="session-1",
        interaction_id=None,
    )
    assert result.error_code == "design_decision_required"
    assert question in result.message
    assert not result.next_tool
    assert approved.design_proposed == before
    assert not is_batch_open("user-1", "session-1")


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", [0, 1])
@pytest.mark.parametrize("description", [None, "", "   ", "TBD"])
async def test_missing_description_refuses_before_staging(
    approved, monkeypatch, operation, description
):
    from app.agentive.tooling import dispatch

    async def must_not_stage(*args, **kwargs):
        pytest.fail("An incomplete description must fail before any staged writes")

    monkeypatch.setattr(dispatch, "dispatch_tool", must_not_stage)
    monkeypatch.setattr(dispatch, "_dispatch_batch_control", must_not_stage)
    operations = _operations()
    operations[operation]["args"]["description"] = description
    result = await scaffold_build.build_approved_design(
        {"operations": operations},
        principal_id="user-1",
        scope="workspace-1",
        session_id="thread-1",
        interaction_id=None,
    )
    assert result.error_code == "invalid_scaffold_plan"
    assert "meaningful description" in result.message
