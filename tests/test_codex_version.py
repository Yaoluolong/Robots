"""Codex upgrades must reach the native capability checks before admission."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from main import Bridge, verify_codex_version
from policy import Denied


class CodexVersionTests(unittest.TestCase):
    def test_standard_versions_reach_protocol_validation(self):
        for version in [b"codex-cli 0.173.0", b"codex-cli 0.177.4",
                        b"codex-cli 0.178.0", b"codex-cli 1.0.0",
                        b"codex-cli 0.178.0-alpha.2", b"codex-cli 0.178.0+build.1"]:
            with self.subTest(version=version):
                verify_codex_version(version)

    def test_unrecognized_binary_identity_is_rejected(self):
        for version in [b"invalid", b"claude-cli 0.177.4",
                        b"codex-cli 0.178.0\nunexpected", b"codex-cli"]:
            with self.subTest(version=version), self.assertRaisesRegex(Denied, "unrecognized Codex CLI"):
                verify_codex_version(version)


class CapabilityAdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_future_version_still_cannot_initialize_without_valid_capabilities(self):
        verify_codex_version(b"codex-cli 0.999.0")
        policy = SimpleNamespace(provider="unit", file=Path("/trusted/policy.json"))
        native = SimpleNamespace(start=AsyncMock(), call=AsyncMock(return_value={}), send=AsyncMock())
        with patch.dict("os.environ", {"PASEO_ALLOWLIST_PROVIDER":"unit", "PASEO_ALLOWLIST_CWD":str(Path.cwd())}), \
             patch("main.plan", AsyncMock(return_value={})), patch("main.Native", return_value=native), \
             patch("main.set_roots", AsyncMock()), \
             patch("main.verify", AsyncMock(side_effect=Denied("unknown native configuration layer"))):
            bridge = Bridge(policy, ["app-server"])
            with self.assertRaisesRegex(Denied, "unknown native configuration layer"):
                await bridge.initialize({})
            self.assertFalse(bridge.ready)
            with self.assertRaisesRegex(Denied, "initialize did not complete"):
                await bridge.handle({"method":"thread/start"})
        native.call.assert_awaited_once_with("initialize", {"capabilities":{"experimentalApi":True}})


class NativeContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_skill_identity_or_enabled_state_is_rejected(self):
        from native import skill_list
        cwd = Path.cwd()
        base = {"name":"example", "path":str(cwd / "SKILL.md"), "enabled":True}
        for missing in base:
            skill = {key:value for key,value in base.items() if key != missing}
            native = SimpleNamespace(call=AsyncMock(return_value={
                "data":[{"cwd":str(cwd), "skills":[skill], "errors":[]}]}))
            with self.subTest(missing=missing), self.assertRaisesRegex(Denied, "cannot verify native skill"):
                await skill_list(native, cwd)

    async def test_unknown_disabled_layer_is_rejected(self):
        from native import config
        native = SimpleNamespace(call=AsyncMock(return_value={
            "layers":[{"name":{"type":"futureSource"}, "config":{}, "disabledReason":"disabled"}],
            "config":{},
        }))
        with self.assertRaisesRegex(Denied, "unknown native configuration layer"):
            await config(native, SimpleNamespace(servers={}), Path.cwd())

    async def test_missing_effective_config_is_reported_as_compatibility_failure(self):
        from native import config
        native = SimpleNamespace(call=AsyncMock(return_value={
            "layers":[{"name":{"type":"sessionFlags"}, "config":{}}],
        }))
        with self.assertRaisesRegex(Denied, "missing effective configuration"):
            await config(native, SimpleNamespace(servers={}), Path.cwd())
