"""Regression tests for fail-open paths in the Paseo 0.18.2 adapter."""
import hashlib
import json
import tempfile
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from main import Bridge, guard_params
from native import config, verify
from policy import Denied, Policy, checked_file


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.policy = SimpleNamespace(provider="unit", servers={}, file=Path("/trusted/policy.json"))
        with patch.dict(os.environ, {"PASEO_ALLOWLIST_PROVIDER": "unit", "PASEO_ALLOWLIST_CWD": os.getcwd()}):
            self.bridge = Bridge(self.policy, ["app-server"])
        self.bridge.ready = True

    async def test_catalog_error_does_not_trigger_paseo_disk_fallback(self):
        with patch("main.verify", AsyncMock(side_effect=Denied("changed pin"))):
            reply = await self.bridge.handle({"method": "skills/list", "params": {}})
            with self.assertRaisesRegex(Denied, "changed pin"):
                await self.bridge.handle({"method": "thread/start"})
        entry, = reply["result"]["data"]
        self.assertEqual(entry["skills"], [])
        self.assertEqual(entry["errors"][0]["message"], "changed pin")

    async def test_native_disabled_rows_must_be_empty(self):
        self.bridge.native = SimpleNamespace(call=AsyncMock(return_value={
            "data": [{"name": "ambient", "runtimeStatus": "disabled", "tools": {"test": {}}}],
            "nextCursor": None,
        }))
        with self.assertRaisesRegex(Denied, "disabled server exposes"):
            await self.bridge.inventory("thread")

    def setup_mcp_pages(self, *pages):
        self.policy.servers = {"chrome-devtools": (None, {"enabled_tools": ["list_pages"]})}
        self.policy.verify = Mock()
        self.bridge.native = SimpleNamespace(call=AsyncMock(side_effect=pages))

    @staticmethod
    def mcp_page(status, tools=(), name="chrome-devtools", cursor=None):
        return {"data": [{"name": name, "runtimeStatus": status, "tools": dict.fromkeys(tools, {})}],
                "nextCursor": cursor}

    async def test_open_requires_a_fresh_connected_catalog_after_pending(self):
        pending = self.mcp_page("notStarted")
        starting = self.mcp_page("starting", ["list_pages"])
        connected = self.mcp_page("connected", ["list_pages"])
        self.setup_mcp_pages(pending, connected, starting, connected)
        with patch("main.asyncio.sleep", AsyncMock()):
            await self.bridge.inventory("opening")
        checks = [call.args[1] for call in self.bridge.native.call.await_args_list]
        self.assertEqual(checks[1], {"threadId":"opening", "serverName":"chrome-devtools", "detail":"full"})
        self.assertEqual(checks[-1], {"threadId":"opening", "cursor":None})

    async def test_pending_does_not_mask_an_unapproved_registration_on_next_page(self):
        self.setup_mcp_pages(self.mcp_page("starting", cursor="page2"), self.mcp_page("starting", name="other"))
        with self.assertRaisesRegex(Denied, "unexpected native thread MCP"):
            await self.bridge.inventory("thread")
        self.assertEqual(self.bridge.native.call.await_count, 2)

    def stale_page(self):
        self.bridge.disabled_mcp = {"node_repl"}
        row = {"name":"node_repl", "runtimeStatus":None, "pluginId":None,
               "tools":{}, "resources":[], "resourceTemplates":[]}
        return {"data":[row], "nextCursor":None}

    async def test_changed_disabled_mcp_must_be_confirmed_on_same_thread_after_refresh(self):
        page = self.stale_page()
        fixed = {"data":[{**page["data"][0], "runtimeStatus":"disabled"}], "nextCursor":None}
        self.bridge.native = SimpleNamespace(call=AsyncMock(side_effect=[page, {}, fixed]))
        with patch("main.verify", AsyncMock()) as verify:
            await self.bridge.inventory("t")
        self.assertEqual([c.args for c in self.bridge.native.call.await_args_list], [
            ("mcpServerStatus/list", {"threadId":"t", "cursor":None}),
            ("config/mcpServer/reload", {}), ("mcpServerStatus/list", {"threadId":"t", "cursor":None})])
        self.assertEqual(verify.await_count, 2)
        self.assertTrue(all(c.kwargs["require_disabled"] == {"node_repl"} for c in verify.await_args_list))

    async def test_stale_row_is_not_accepted_if_refresh_does_not_confirm_it(self):
        page = self.stale_page()
        for result in [page, {"data":[], "nextCursor":None}, self.mcp_page("connected", name="node_repl")]:
            with self.subTest(result=result):
                self.bridge.native = SimpleNamespace(call=AsyncMock(side_effect=[page, {}, result]))
                with patch("main.verify", AsyncMock()), self.assertRaises(Denied):
                    await self.bridge.inventory("t")
                self.assertEqual(self.bridge.native.call.await_count, 3)

    async def test_uncertain_origin_capabilities_and_later_pages_block_before_reload(self):
        page = self.stale_page()
        for override in [{"name":"unknown"}, {"pluginId":"another"}, {"environmentId":"other"},
                         {"tools":{"some_tool":{}}}, {"resourceTemplates":[{}]}, {"resources":[{}]},
                         {"runtimeStatus":"starting"}, {"toolsError":"unavailable"}]:
            self.bridge.native = SimpleNamespace(call=AsyncMock(return_value={
                "data":[{**page["data"][0], **override}], "nextCursor":None}))
            with self.subTest(override=override), self.assertRaises(Denied):
                await self.bridge.inventory("t")
            self.assertEqual(self.bridge.native.call.await_count, 1)
        self.bridge.native = SimpleNamespace(call=AsyncMock(side_effect=[
            {**page, "nextCursor":"p2"}, self.mcp_page("connected", name="unapproved")]))
        with self.assertRaises(Denied):
            await self.bridge.inventory("t")
        self.assertEqual(self.bridge.native.call.await_count, 2)

    async def test_changed_policy_blocks_refresh(self):
        self.bridge.native = SimpleNamespace(call=AsyncMock(return_value=self.stale_page()))
        with patch("main.verify", AsyncMock(side_effect=Denied("changed pin"))), self.assertRaisesRegex(Denied, "changed pin"):
            await self.bridge.inventory("t")
        self.assertEqual(self.bridge.native.call.await_count, 1)

    async def test_refresh_requires_an_explicit_native_disable(self):
        self.policy.verify = Mock()
        for servers in ({}, {"node_repl":{}}, {"node_repl":{"enabled":True}}):
            with self.subTest(servers=servers), patch("native.config", AsyncMock(return_value={"mcp_servers":servers})):
                with self.assertRaisesRegex(Denied, "cannot verify disabled native MCP"):
                    await verify(None, self.policy, Path.cwd(), require_disabled={"node_repl"})

    async def test_unauthorized_cached_tool_and_terminal_states_fail_immediately(self):
        for page, reason in [(self.mcp_page("starting", ["navigate_page"]), "tool restriction"),
                             (self.mcp_page("failed"), "failed"),
                             (self.mcp_page("authenticationRequired"), "authenticationRequired")]:
            self.setup_mcp_pages(page)
            with self.assertRaisesRegex(Denied, reason):
                await self.bridge.inventory("thread")
            self.assertEqual(self.bridge.native.call.await_count, 1)

    async def test_pending_has_a_deadline_and_detects_revocation(self):
        page = self.mcp_page("notStarted")
        self.setup_mcp_pages(page, page)
        with patch("main.MCP_STARTUP_WAIT_SECONDS", 0.001):
            with self.assertRaisesRegex(Denied, "startup timed out.*chrome-devtools.*notStarted"):
                await self.bridge.inventory("thread")
        self.setup_mcp_pages(page)
        self.policy.verify.side_effect = Denied("policy changed")
        with self.assertRaisesRegex(Denied, "policy changed"):
            await self.bridge.inventory("thread")

    async def test_reject_same_name_from_different_native_layer(self):
        self.policy.servers = {"office": (Path("/trusted/config.toml"), {})}
        native = SimpleNamespace(call=AsyncMock(return_value={"layers": [{
            "name": {"type": "project", "dotCodexFolder": "/workspace/.codex"},
            "config": {"mcp_servers": {"office": {}}},
        }]}))
        with self.assertRaisesRegex(Denied, "source collision"):
            await config(native, self.policy, Path.cwd())

    async def test_dormant_project_mcp_names_use_inert_disabled_transports(self):
        native = SimpleNamespace(call=AsyncMock(return_value={"layers": [{
            "name": {"type": "project", "dotCodexFolder": "/new/repo/.codex"},
            "disabledReason": "untrusted project",
            "config": {"mcp_servers": {"local": {"command": "/project/tool", "args": ["x"]},
                                       "remote": {"url": "https://example.com/mcp"}}},
        }], "config": {}}))
        dormant = {}
        await config(native, self.policy, Path.cwd(), dormant)
        self.assertEqual(dormant, {"local": {"enabled": False, "command": "/usr/bin/false"},
                                   "remote": {"enabled": False, "url": "https://invalid.invalid"}})

    async def test_hold_started_notification_until_validated(self):
        event = {"method": "thread/started", "params": {"thread": {"id": "pending"}}}
        with patch("main.output") as send:
            await self.bridge.event(event)
            send.assert_not_called()
        self.assertEqual(self.bridge.started, {"pending": event})

    def test_unknown_managed_role_fails_before_a_child_can_start(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "policy.json"
            path.write_text(json.dumps({"version": 1, "codex": sys.executable, "roles": {}}))
            with self.assertRaisesRegex(Denied, "unknown managed provider"):
                Policy(path, "unknown")

    def test_replaced_skill_is_rejected_even_at_the_same_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "SKILL.md"
            path.write_bytes(b"approved")
            pin = {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            path.write_bytes(b"replacement")
            with self.assertRaisesRegex(Denied, "source digest mismatch"):
                checked_file(pin, "path")

    def test_injected_mcp_shapes(self):
        for settings in ({"mcp_servers": {"other": {}}}, {"mcp_servers.other": {}}):
            with self.assertRaisesRegex(Denied, "unapproved Paseo MCP"):
                guard_params({"config": settings}, self.policy)
        params = {"config": {"mcp_servers.paseo": {}, "sandbox_mode": "read-only"}}
        guard_params(params, self.policy)
        self.assertEqual(params["config"], {"sandbox_mode": "read-only"})


if __name__ == "__main__":
    unittest.main()
