import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from policy import Denied, definition_bytes, server_definition
from native import config


class NativeDefinitionTests(unittest.IsolatedAsyncioTestCase):
    def test_unrelated_trust_changes_do_not_repin_server(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory).resolve() / "config.toml"
            original = '[mcp_servers.design]\ncommand="/usr/bin/true"\nenabled_tools=["js","other"]\n'
            source.write_text(original)
            checksum = hashlib.sha256(definition_bytes(source, source.read_bytes(), "design")).hexdigest()
            ref = {"source": str(source), "sha256": checksum, "scope": "definition", "limit": ["js"]}
            source.write_text(original + '\n[projects.example]\ntrust_level="trusted"\n')
            self.assertEqual(server_definition("design", ref)[1]["enabled_tools"], ["js"])
            with self.assertRaisesRegex(Denied, "invalid role tool selection"):
                server_definition("design", {**ref, "tools": ["other"]})
            source.write_text(original.replace("/usr/bin/true", "/usr/bin/false"))
            with self.assertRaisesRegex(Denied, "digest mismatch"):
                server_definition("design", ref)

    async def test_scoped_source_must_be_in_active_native_layer(self):
        policy = SimpleNamespace(servers={"design": (Path("/test/config.toml"), {})},
                                 role={"mcp": {"design": {"scope": "definition"}}})
        native = SimpleNamespace(call=AsyncMock(return_value={"config": {}, "layers": [
            {"name": {"type": "user", "file": "/test/config.toml"}, "config": {}}]}))
        with self.assertRaisesRegex(Denied, "absent from active layers"):
            await config(native, policy, Path.cwd())
