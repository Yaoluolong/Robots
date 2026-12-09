import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from profile_store import commit, finish
from policy import Denied


class ProfileTransactionTests(unittest.TestCase):
    def test_reload_failure_is_recovered_without_reapplying_the_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            directory = home / "role-allowlist"
            directory.mkdir()
            cfg = home / "config.json"
            cfg.write_bytes(b"{}")
            with patch("profile_store.subprocess.run",return_value=SimpleNamespace(returncode=1)):
                with self.assertRaisesRegex(Denied, "重载失败"):
                    commit(home, [("config", cfg, b"{}", {"version": 1})])
            self.assertEqual(json.loads(cfg.read_bytes()), {"version":1})
            self.assertTrue((directory / ".profile-transaction").exists())
            with patch("profile_store.subprocess.run",return_value=SimpleNamespace(returncode=0)):
                finish(home)
            self.assertFalse((directory / ".profile-transaction").exists())

    def test_changed_native_config_cancels_before_any_policy_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            directory = home / "role-allowlist"
            directory.mkdir()
            cfg, pol = home / "config.json", directory / "policy.json"
            cfg.write_bytes(b"changed")
            pol.write_bytes(b"old")
            with self.assertRaisesRegex(Denied, "配置已变化"):
                commit(home, [("policy", pol, b"old", {}), ("config", cfg, b"original", {})])
            self.assertEqual(pol.read_bytes(), b"old")
            self.assertEqual(list(directory.iterdir()), [pol])
