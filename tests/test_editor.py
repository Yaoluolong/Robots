import hashlib
import json
import sys
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from editor import Editor
from policy import Denied, Policy


class RoleEditorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.enterContext(patch.dict("os.environ", {"HOME": str(home), "CODEX_HOME": str(home / ".codex")}))
        self.editor = Editor(home)
        self.editor.directory.mkdir(mode=0o700)
        self.skill = home / "SKILL.md"
        self.skill.write_text("---\nname: sample\ndescription: test\n---\n")
        source = home / "servers.json"
        source.write_text(json.dumps({"docs": {"url": "https://example.org/mcp", "enabled_tools": ["search", "read"]}}))
        def pin(path, field):
            return {field: str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        self.source = pin(source, "source")
        self.original = {"profile": "A", "skills": [pin(self.skill, "path")], "mcp": {"docs": self.source}}
        self.editor.policy_path.write_text(json.dumps({"version": 1, "codex": sys.executable, "roles": {
            "a": self.original, "b": {"profile": "B", "skills": [], "mcp": {}},
        }}))
        profiles = [{"provider": k, "id": k.upper(), "name": k} for k in ("a", "b", "c")]
        aliases = {k: {"command": ["python3", "/test/launcher/main.py", str(self.editor.policy_path), k]} for k in ("a", "b")}
        (home / "config.json").write_text(json.dumps({"agents": {"providers": aliases}, "daemon": {"agentProfiles": profiles}}))

    def call(self, request):
        import subprocess
        process = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parents[1] / "tools/editor.py"),
                                  str(self.editor.home)], input=json.dumps(request), text=True, capture_output=True, check=True)
        return json.loads(process.stdout)

    def test_archived_profile_remains_bound_but_cannot_be_edited(self):
        before = self.editor.read()
        policy = json.loads(self.editor.policy_path.read_bytes())
        policy["roles"]["a"]["archived"] = True
        self.editor.policy_path.write_text(json.dumps(policy))
        state = self.editor.read()
        self.assertNotEqual(state["revision"], before["revision"])
        self.assertEqual([p["id"] for p in state["profiles"]], ["B", "C"])
        self.assertIn("error", self.call({"action": "delete", "revision": state["revision"], "profile": "A"}))
        self.assertEqual(Policy(self.editor.policy_path, "a").role, {**self.original, "archived": True})

    def test_revocation_keeps_choices_and_conflicts_do_not_overwrite(self):
        initial = self.editor.read()
        saved = self.call({"action": "save", "revision": initial["revision"], "profile": "A", "grants": []})["state"]
        self.assertEqual(saved["profiles"][0]["grants"], [])
        self.assertEqual(saved["options"], initial["options"])
        self.assertIn("error", self.call({"action": "save", "revision": initial["revision"], "profile": "A",
                                          "grants": initial["profiles"][0]["grants"]}))
        self.assertEqual(Policy(self.editor.policy_path, "a").skills, {})
        self.assertIn("error", self.call({"action": "save", "revision": saved["revision"], "profile": "C", "grants": []}))

    def test_tool_subset_reaches_the_launch_validator(self):
        state = self.editor.read()
        server = next(v for v in state["options"] if v["kind"] == "mcp")
        self.editor.save({"profile": "B", "grants": [{"id": server["id"], "tools": ["search"]}]})
        allowed = Policy(self.editor.policy_path, "b")
        self.assertEqual(allowed.servers["docs"][1]["enabled_tools"], ["search"])
        self.assertEqual(Policy(self.editor.policy_path, "a").role, self.original)
        with self.assertRaises(Denied):
            self.editor.save({"profile": "B", "grants": [{"id": server["id"], "tools": ["other"]}]})

    def test_new_robot_saves_auto_review_in_native_profile(self):
        self.editor.read()
        request = {"action": "create", "fields": {"name": "Example", "category": "Tests",
                   "model": "gpt-6.1-terra", "systemPrompt": ""}, "grants": []}
        with patch("profile_store.subprocess.run") as reload:
            reload.return_value.returncode = 0
            self.editor.profile_change(request)
        config = json.loads((self.editor.home / "config.json").read_bytes())
        created = next(p for p in config["daemon"]["agentProfiles"] if p["name"] == "Example")
        self.assertEqual(created["modeId"], "auto-review")
        self.assertEqual(config["agents"]["providers"][created["provider"]]["label"], "Example")
        self.assertEqual(Policy(self.editor.policy_path, created["provider"]).role["skills"], [])

    def test_prompt_edit_preserves_a_custom_provider_label(self):
        config = self.editor.home / "config.json"
        data = json.loads(config.read_bytes())
        data["agents"]["providers"]["b"]["label"] = "Studio · Producer"
        data["daemon"]["agentProfiles"][1]["model"] = "gpt-6.1-terra"
        config.write_text(json.dumps(data))
        role = self.editor.read()["profiles"][1]
        fields = dict(name=role["name"], category=role["category"], model=role["model"],
                      systemPrompt="Delegate copywriting only to an explicitly selected writer.")
        with patch("profile_store.subprocess.run") as reload:
            reload.return_value.returncode = 0
            self.editor.profile_change(dict(action="update", profile="B", fields=fields, grants=[]))
            self.assertEqual(json.loads(config.read_bytes())["agents"]["providers"]["b"]["label"],
                             "Studio · Producer")
            self.editor.read()
            fields["name"] = "Producer"
            self.editor.profile_change(dict(action="update", profile="B", fields=fields, grants=[]))
            self.assertEqual(json.loads(config.read_bytes())["agents"]["providers"]["b"]["label"], "Producer")

    def test_workspace_picker_receives_saved_thinking_or_no_override(self):
        path = self.editor.home / "config.json"
        config = json.loads(path.read_bytes())
        config["daemon"]["agentProfiles"][0]["thinkingOptionId"] = "high"
        path.write_text(json.dumps(config))
        profiles = {p["id"]: p for p in self.editor.read()["profiles"]}
        self.assertEqual(profiles["A"]["thinkingOptionId"], "high")
        self.assertNotIn("thinkingOptionId", profiles["B"])

    def test_thinking_can_be_set_on_create_changed_preserved_and_cleared(self):
        self.editor.read()
        fields = {"name": "Thinking test", "category": "Tests", "model": "gpt-6.1-terra",
                  "systemPrompt": "", "thinkingOptionId": "high"}
        with patch("profile_store.subprocess.run") as reload:
            reload.return_value.returncode = 0
            self.editor.profile_change({"action": "create", "fields": fields, "grants": []})
            def saved():
                return next(p for p in self.editor.read()["profiles"] if p["name"] == fields["name"])
            role = saved()
            self.assertEqual(role["thinkingOptionId"], "high")
            update = {"action": "update", "profile": role["id"], "fields": fields, "grants": []}
            fields["thinkingOptionId"] = "medium"
            self.editor.profile_change(update)
            self.assertEqual(saved()["thinkingOptionId"], "medium")
            del fields["thinkingOptionId"]  # An older client submits only the fields it knows.
            self.editor.profile_change(update)
            self.assertEqual(saved()["thinkingOptionId"], "medium")
            fields["thinkingOptionId"] = None
            self.editor.profile_change(update)
            self.assertNotIn("thinkingOptionId", saved())

    def test_changed_file_cannot_be_silently_repinned(self):
        state = self.editor.read()
        self.skill.write_text("---\nname: replacement\n---\n")
        with self.assertRaises(Denied):
            self.editor.save({"profile": "B", "grants": state["profiles"][0]["grants"]})
        old_pin = self.original["skills"][0]["sha256"]
        self.editor.register({"kind": "skill", "path": str(self.skill), "name": ""})
        self.assertEqual(self.editor.policy["roles"]["a"]["skills"][0]["sha256"], old_pin)

    def test_new_plugin_grants_are_fixed_before_the_cache_can_update(self):
        plugin = self.editor.home / '.codex/plugins/cache/market/demo/1'
        skill = plugin / 'skills/example/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: cached-example\n---\nApproved plugin instructions\n')
        self.editor.read()
        self.editor.register({'kind':'skill','path':str(skill),'name':''})
        state = self.editor.read()
        selected = next(o for o in state['options'] if o['name']=='cached-example')
        self.assertIn('/vendor/plugin-skills/', selected['path'])
        self.editor.save({'profile':'B','grants':[{'id':selected['id'],'tools':None}]})
        pin = self.editor.policy['roles']['b']['skills'][0]
        before = Path(pin['path']).read_bytes()
        skill.write_text('Updated plugin cache')
        Policy(self.editor.policy_path, 'b').verify()
        self.assertEqual(Path(pin['path']).read_bytes(), before)

    def test_selecting_a_discovered_plugin_skill_also_freezes_it(self):
        from editor import option, option_id
        plugin = self.editor.home / '.codex/plugins/cache/market/demo/1'
        skill = plugin / 'skills/discovered/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: discovered-plugin\n---\nApproved instructions\n')
        self.editor.read()
        ref = {'path':str(skill),'sha256':hashlib.sha256(skill.read_bytes()).hexdigest()}
        item = option('skill','',ref); key = option_id(item)
        self.editor.options[key] = item
        self.editor.save({'profile':'B','grants':[{'id':key,'tools':None}]})
        saved = self.editor.policy['roles']['b']['skills'][0]
        self.assertIn('/vendor/plugin-skills/', saved['path'])
        self.assertEqual(saved['sha256'], ref['sha256'])
        self.assertNotIn(str(skill), self.editor.catalog_path.read_text())

    def test_global_candidates_need_explicit_grants_and_keep_pins(self):
        home = self.editor.home
        files = [home / ".codex/skills/personal/SKILL.md", home / ".agents/skills/shared/SKILL.md",
                 home / ".codex/skills/.system/system/SKILL.md"]
        plugin = home / ".codex/plugins/cache/shop/demo/v1"
        files.append(plugin / "tools/nested/SKILL.md")
        for f in files:
            f.parent.mkdir(parents=True)
            f.write_text(f"---\nname: {f.parent.name}\n---\n")
        (plugin / ".codex-plugin").mkdir()
        (plugin / ".codex-plugin/plugin.json").write_text('{"skills":["./tools/nested"],"mcpServers":"./servers.json"}')
        (plugin / "servers.json").write_text('{"mcpServers":{"from-plugin":{"url":"https://example.org/mcp"}}}')
        config = home / ".codex/config.toml"
        config.write_text('[plugins."demo@shop"]\nenabled=true\n[mcp_servers.global]\nurl="https://example.org"\n'
                          '[mcp_servers.off]\nenabled=false\ncommand="/usr/bin/false"\n')
        state = self.editor.read()
        names = {x["name"]: x for x in state["options"]}
        self.assertTrue({"personal", "shared", "system", "nested", "global", "from-plugin", "off"} <= names.keys())
        self.assertIsNotNone(names["off"]["error"])
        self.assertFalse(self.editor.catalog_path.exists())
        self.assertEqual(self.editor.profiles[1]["grants"], [])
        self.editor.save({"profile": "B", "grants": [{"id": names[n]["id"], "tools": None} for n in ("shared", "global")]})
        pins = Policy(self.editor.policy_path, "b")
        self.assertEqual(pins.role["mcp"]["global"]["scope"], "definition")
        self.assertNotIn(str(files[0]), self.editor.catalog_path.read_text())
        self.assertNotIn("https://example.org", self.editor.catalog_path.read_text())
        files[1].write_text("---\nname: changed\n---\n")
        fresh = self.editor.read()
        old = next(o for o in fresh["options"] if o["id"] == names["shared"]["id"])
        self.assertIsNotNone(old["error"])
        with self.assertRaises(Denied):
            pins.verify()
