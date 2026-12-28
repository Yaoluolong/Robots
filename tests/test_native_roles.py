import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from configure import bootstrap
from editor import Editor
from health import audit
from policy import Denied


class NativeRoleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.home), "CODEX_HOME": str(self.home / "codex")}))
        self.config = self.home / "config.json"
        self.config.write_text('{"daemon":{"agentProfiles":[{"id":"other","provider":"pi","name":"Other"}]}}')
        self.editor = Editor(self.home)
        self.editor.directory.mkdir(mode=0o700)
        with patch("configure.shutil.which", return_value=None):
            bootstrap(self.editor.directory, {})
        self.editor.read()
        self.fields = dict(engine="pi", name="QA", category="Game", model="vendor/alpha",
                           thinkingOptionId="high", systemPrompt="Internal instructions")

    def create(self, **fields):
        self.editor.profile_change(dict(action="create", fields={**self.fields, **fields}, grants=[]))
        return self.editor.read()["profiles"][-1]

    def test_native_providers_without_codex_and_no_shared_host_edits(self):
        originals = {p:p.read_bytes() for p in (self.config, self.editor.policy_path, self.editor.catalog_path)}
        roles = [self.create(engine=engine) for engine in ("pi", "claude", "opencode", "copilot", "antigravity", "pi")]
        self.assertEqual(len({r["id"] for r in roles}), len(roles))
        for role in roles:
            self.assertEqual(role["state"], "native")
            self.assertEqual(role["provider"], role["engine"])
            self.assertEqual(role["grants"], [])
        revision = self.editor.revision
        self.assertEqual(Editor(self.home).read()["revision"], revision)
        report = audit(self.home, roles_only=True)
        self.assertEqual(len(report["roles"]), len(roles))
        self.assertNotIn("Internal instructions", json.dumps(report))
        self.editor.profile_change(dict(action="delete", profile=roles[0]["id"]))
        remaining = self.editor.read()["profiles"]
        self.assertEqual(remaining[0]["state"], "unmanaged")
        self.assertEqual(remaining[1:], roles[1:])
        self.assertNotEqual(self.editor.revision, revision)
        for path, original in originals.items():
            self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.editor.directory / "previous-commands.json").exists())

    def test_antigravity_manager_preserves_provider_and_resets_thinking(self):
        script = Path(__file__).resolve().parents[1] / "skills/robots-manager/scripts/robots.py"

        def manage(*args):
            return json.loads(subprocess.check_output([sys.executable, script, "--home", self.home, *args]))

        revision = manage("list")["revision"]
        state = manage("create", "--revision", revision, "--engine", "antigravity", "--category", "Game",
                       "--name", "Lead", "--model", "gemini-4-neon", "--thinking", "xhigh")
        role = state["profiles"][-1]
        self.assertEqual(role["provider"], "antigravity")
        self.assertEqual(role["thinkingOptionId"], "xhigh")
        for args, expected in ((("--thinking", "default"), None), (("--thinking", "high"), "high"),
                               (("--model", "gemini-pro-orchestrator"), None)):
            state = manage("update", role["id"], "--revision", state["revision"], *args)
            updated = state["profiles"][-1]
            self.assertEqual(updated["provider"], "antigravity")
            self.assertEqual(updated.get("thinkingOptionId"), expected)
        self.assertEqual(updated["model"], "gemini-pro-orchestrator")

    def test_installed_team_preflight_runs_in_isolated_python(self):
        role = self.create(model="vendor/alpha")
        directory = self.editor.directory
        raw = subprocess.check_output([directory / "editor-python", "-I", directory / "bundle/tools/health.py",
                                       self.home, "--roles-only", "--team", "--refresh-paseo-skills"])
        data = json.loads(raw)
        self.assertTrue(data["ok"])
        self.assertEqual(data["native"][role["id"]]["engine"], "pi")
        self.assertEqual(data["roles"][0]["profile"], role["id"])

    def test_updates_preserve_identity_and_do_not_transfer_grants(self):
        role = self.create()
        save = dict(action="update", profile=role["id"], fields=self.fields, grants=[])
        for invalid in ({"grants":[{"id":"untrusted"}]}, {"fields":{**self.fields, "engine":"codex"}},
                        {"fields":{**self.fields, "engine":"claude"}}):
            with self.assertRaises(Denied):
                self.editor.profile_change({**save, **invalid})
        with self.assertRaises(Denied):
            self.editor.save(dict(profile=role["id"], grants=[]))
        fields = {**self.fields, "model":"other/model"}
        del fields["thinkingOptionId"]
        self.editor.profile_change({**save, "fields":fields})
        changed = self.editor.read()["profiles"][-1]
        self.assertEqual(changed["id"], role["id"])
        self.assertNotIn("thinkingOptionId", changed)
        with self.assertRaises(Denied):
            self.create(engine="arbitrary")
        with self.assertRaises(Denied):
            self.create(model="a\n--option")

    def test_disabled_and_corrupted_bindings_fail_closed(self):
        role = self.create()
        self.config.write_text('{"agents":{"providers":{"pi":{"enabled":false}}}}')
        self.assertIn("启用", self.editor.read()["profiles"][-1]["issue"])
        path = self.editor.native_path
        path.write_text(json.dumps({role["id"]:{**self.fields,"engine":"codex"}}))
        with self.assertRaises(Denied):
            self.editor.read()

    def test_codex_needed_only_when_creating_first_managed_role(self):
        self.create()
        with patch("editor.shutil.which", return_value=None), self.assertRaisesRegex(Denied, "Codex CLI"):
            self.create(engine="codex", model="gpt")
        with patch("editor.shutil.which", return_value=sys.executable), patch("profile_store.subprocess.run") as reload:
            reload.return_value.returncode = 0
            self.create(engine="codex", model="gpt")
        self.assertEqual(json.loads(self.editor.policy_path.read_bytes())["codex"],sys.executable)
        self.assertEqual([r["state"] for r in self.editor.read()["profiles"]],["unmanaged","managed","native"])
