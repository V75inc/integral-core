"""Presentation does not grant or suppress access to any Track."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.services import synergy_goals, workspace_features


class TrackNavigationTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = SimpleNamespace(workspace="w", app="app", needs="a", offers="b")
        self.bindings = SimpleNamespace(
            tracks={"goal": "g", "strategy": "s", "action": "work", "evidence": "proof"}
        )
        self.provider = SimpleNamespace(
            navigation_app_id="app",
            navigation_sources=AsyncMock(return_value={"a"}),
        )
        self.provider.managed_catalog = "app"
        self.role = AsyncMock(return_value="owner")
        self.loc = AsyncMock(
            side_effect=lambda _, tid: SimpleNamespace(
                workspace_id="w",
                app_id="app" if tid == "a" else "another",
                track_id=tid,
            )
        )
        for change in (
            patch.object(synergy_goals, "locate_resource", self.loc),
            patch.object(
                workspace_features, "_registry", {("w", "module"): self.provider}
            ),
            patch.object(workspace_features, "can_access_workspace", self.role),
            patch.object(
                synergy_goals, "records", AsyncMock(return_value=self.bindings)
            ),
        ):
            change.start()
            self.addCleanup(change.stop)

    async def test_bound_sources_only(self):
        self.assertEqual(await synergy_goals.source_tracks(self.config), {"a"})
        self.bindings.tracks["goal"] = "a"
        self.assertFalse(await synergy_goals.source_tracks(self.config))
        self.bindings.tracks.pop("goal")
        self.assertFalse(await synergy_goals.source_tracks(self.config))

    async def test_external_sources_are_never_hidden(self):
        self.config.inputs = ("external",)
        self.assertFalse(await synergy_goals.source_tracks(self.config))
        self.loc.assert_not_called()

    async def test_one_active_installation_only(self):
        for ws, app in [("other", "app"), ("w", "other")]:
            self.assertFalse(
                await workspace_features.retained_inputs(ws, "viewer", app_id=app)
            )
        self.provider.navigation_sources.assert_not_called()
        self.assertEqual(await workspace_features.retained_inputs("w", "viewer"), {"a"})
        self.provider.navigation_sources.assert_awaited_once_with("viewer")

    async def test_no_escalation_or_generic_extension(self):
        self.role.return_value = "guest"
        self.assertFalse(await workspace_features.retained_inputs("w", "viewer"))
        self.provider.navigation_sources.assert_not_called()
        with self.assertRaises(workspace_features.InsufficientPermissionsError):
            workspace_features.check_catalog_change("w", "app")
        workspace_features.check_catalog_change("w", "app", installer=self.provider)
        workspace_features.check_catalog_change("w", "other")
        workspace_features.check_catalog_change("other", "app")

    async def test_detach_during_read(self):
        async def detach(user):
            workspace_features._registry.clear()
            return {"a"}

        self.provider.navigation_sources.side_effect = detach
        self.assertFalse(await workspace_features.retained_inputs("w", "viewer"))

    async def test_unavailable_provider_leaves_authorized_rows_intact(self):
        self.provider.navigation_sources.side_effect = RuntimeError("offline")
        with self.assertLogs(workspace_features.__name__, level="WARNING"):
            self.assertFalse(await workspace_features.retained_inputs("w", "viewer"))


class FeedBoundaryTest(IsolatedAsyncioTestCase):
    async def test_internal_records_are_excluded_before_pagination_only(self):
        from app.services import feed_visibility as fv
        from app.services.entry_listing import view_filter_clauses

        db = SimpleNamespace(
            find=AsyncMock(
                return_value=[
                    {
                        "context": {
                            "tracks": {
                                "goal": "g",
                                "strategy": "s",
                                "action": "a",
                                "evidence": "e",
                            }
                        }
                    }
                ]
            )
        )
        with patch.object(
            fv, "get_default_context", return_value=SimpleNamespace(database=db)
        ):
            tags = [{"field": "tags", "operator": "eq", "value": ["tag"]}]
            filters = await fv.feed_criteria("reader", "w", None, tags)
            assert db.find.call_args.args[1] == {
                "entity": "SynergyRecords",
                "context.workspace": {"$in": ["w"]},
            }
            assert view_filter_clauses(filters) == [
                {"context.tags": {"$all": ["tag"]}},
                {"context.track_id": {"$nin": ["a", "e", "g", "s"]}},
            ]
            db.find.return_value = []
            assert await fv.feed_criteria("reader", "w", "operations", tags) == tags
            assert db.find.call_args.args[1]["context.app"] == "operations"

    async def test_cross_workspace_activity_uses_only_the_readers_workspaces(self):
        from app.services import feed_visibility as fv

        visible = [SimpleNamespace(workspace_id=w) for w in ["a", "a", "b"]]
        with (
            patch(
                "app.services.permissions.get_user_accessible_tracks",
                AsyncMock(return_value=visible),
            ),
            patch.object(
                fv, "internal_tracks", AsyncMock(return_value={"r"})
            ) as lookup,
        ):
            assert await fv.feed_criteria("reader", None, None, []) == [
                {"field": "track_id", "op": "not_in", "value": ["r"]}
            ]
            lookup.assert_awaited_once_with({"a", "b"}, None)
