import fcntl
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from configure import ROOT, Denied, bootstrap, runtime_is_current


class BootstrapTests(unittest.TestCase):
    def test_first_install_and_repeated_bootstrap_preserve_user_policy(self):
        with tempfile.TemporaryDirectory() as tmp, patch("configure.bundle"), patch("configure.shutil.which", return_value="/usr/bin/codex"):
            directory = Path(tmp)
            bootstrap(directory, {"version": 1})
            policy = directory / "policy.json"
            self.assertEqual(json.loads(policy.read_bytes())["roles"], {})
            self.assertEqual(json.loads((directory / "sources.json").read_bytes()), [])
            raw = b'{"version":1,"codex":"/usr/bin/codex","roles":{"custom":{"profile":"kept","skills":[],"mcp":{}}}}'
            policy.write_bytes(raw)
            bootstrap(directory, {})
            self.assertEqual(policy.read_bytes(), raw)

    def test_wired_launcher_with_missing_policy_is_not_reinitialized(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            policy = directory / "policy.json"
            cfg = {"agents":{"providers":{"robot":{"command":["python", "main.py", str(policy), "robot"]}}}}
            with self.assertRaisesRegex(Denied, "策略缺失"):
                bootstrap(directory, cfg)
            self.assertFalse(policy.exists())

    def test_reopen_current_runtime_does_not_wait_for_editor_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            directory = home / "role-allowlist"
            directory.mkdir()
            (home / "config.json").write_text("{}")
            with patch("configure.shutil.which", return_value="/usr/bin/codex"):
                bootstrap(directory, {})
            self.assertTrue(runtime_is_current(directory))
            with (directory / ".install.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                for source in [ROOT, directory / "bundle"]:
                    subprocess.run([sys.executable, "-I", source / "tools/configure.py", "bootstrap",
                                    "--home", home], check=True, timeout=4)
            (directory / "bundle/launcher/native.py").write_text("# local edit")
            self.assertFalse(runtime_is_current(directory))
            with self.assertRaisesRegex(Denied, "review update"):
                bootstrap(directory, {})
