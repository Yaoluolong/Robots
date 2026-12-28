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

    def test_known_upgrade_keeps_a_complete_backup_and_refuses_later_drift(self):
        import hashlib
        from configure import PREVIOUS_FILES
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            directory = home / "role-allowlist"
            directory.mkdir()
            (home / "config.json").write_text('{"daemon":{}}')
            bootstrap(directory,{})
            (directory / "native-roles.json").write_text("{}")
            target = directory / "bundle/launcher/main.py"
            old = b"# known, previously shipped launcher\n"
            target.write_bytes(old)
            with patch.dict(PREVIOUS_FILES, {"launcher/main.py":{hashlib.sha256(old).hexdigest()}}):
                bootstrap(directory,{})
            backup, = directory.glob("backup-robots-*")
            self.assertEqual(backup.stat().st_mode & 0o777,0o700)
            self.assertEqual((backup/"bundle/launcher/main.py").read_bytes(),old)
            self.assertEqual((backup/"config.json").read_bytes(),(home/"config.json").read_bytes())
            for item in ("native-roles.json","policy.json","sources.json"):
                self.assertEqual((backup/item).read_bytes(),(directory/item).read_bytes())
            self.assertTrue(runtime_is_current(directory))
            target.write_bytes(b"# custom edit\n")
            with self.assertRaisesRegex(Denied,"review update"):
                bootstrap(directory,{})
            self.assertEqual(target.read_bytes(),b"# custom edit\n")
            self.assertEqual(list(directory.glob("backup-robots-*")),[backup])

    def test_bundle_rejects_symlinked_module_before_any_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()/"role-allowlist"
            directory.mkdir()
            bootstrap(directory,{})
            path = directory/"bundle/launcher/antigravity_hook.py"
            original = path.read_bytes()
            outside = directory.parent/"outside.py"
            path.rename(outside)
            path.symlink_to(outside)
            with self.assertRaisesRegex(Denied,"invalid bundle path"):
                bootstrap(directory,{})
            self.assertEqual(outside.read_bytes(),original)
