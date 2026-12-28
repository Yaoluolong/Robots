"""Exercise the real hook, grant writer and generated shell entry without a model."""
import concurrent.futures
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "launcher"), str(ROOT / "tools")]
import antigravity_guard as guard
import antigravity_hook as hook
from guardrail import command_argv, validate_guardrail
from capability_store import mutate, store_path
from native_roles import fields_for
from policy import Denied

BASE = dict(mode="enforced", writePaths=["projects/*/narration-draft.md", "projects/*/reviews/*.notes.md"],
            shellCommands=["./motion status", "./motion direct", "./motion plan", "./motion continuity"],
            allowWebSearch=False, allowSubagents=False, allowMcpTools=[])


class GuardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.dir = self.home / "role-allowlist"
        self.dir.mkdir(mode=0o700)
        self.cwd = self.home / "studio with spaces"
        self.project = self.cwd / "projects/demo"
        self.project.mkdir(parents=True)
        self.b = dict(agentId="member-1", roleId="robot-native-"+"a"*32, leadId="director",
                      taskKey="story", workspaceId="ws-1", cwd=str(self.cwd))
        self.native = self.dir / "native-roles.json"
        self.role = dict(engine="antigravity", model="gemini-4-neon", name="Test", category="Video",
                         systemPrompt="Test", guardrail=BASE)
        self.configure(BASE)
        self.gemini, self.env = guard.prepare(self.home, self.b["agentId"], self.b["roleId"], self.cwd)
        self.file = store_path(self.home, self.b["agentId"])
        self.send("dispatch", assignment="assignment-1", items=[])

    def configure(self, base):
        self.native.write_text(json.dumps({self.b["roleId"]:{**self.role, "guardrail":base}}))
        self.send("open")

    def send(self, op, **changes):
        return mutate(self.home, dict(self.b, op=op, **changes))

    def payload(self, name, **args):
        return dict(hookEventName="PreToolUse", cwd=str(self.cwd), workspacePaths=[str(self.cwd)],
                    toolCall=dict(id="call-123", name=name, args=args))

    def invoke(self, name, **args):
        return self.script(json.dumps(self.payload(name, **args)))

    def script(self, data, env=None, shell=False):
        cmd = guard.hook_command() if shell else [sys.executable, "-IB", ROOT / "launcher/antigravity_hook.py"]
        result = subprocess.run(cmd, shell=shell, input=data, text=True, capture_output=True, timeout=10,
                                env={**os.environ, **self.env, **(env or {})})
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        reply = json.loads(result.stdout)
        self.assertIn(reply["decision"], ("allow", "auto_approve", "deny"))
        if reply["decision"] == "deny":
            self.assertEqual(set(reply), {"decision", "reason"})
            self.assertTrue(reply["reason"].startswith("ROBOTS_DENY:"))
        return reply

    def allow(self, name, **args):
        result = self.invoke(name, **args)
        self.assertIn(result["decision"], ["allow", "auto_approve"], result)

    def deny(self, name, **args):
        result = self.invoke(name, **args)
        self.assertEqual(result["decision"], "deny", result)
        return result["reason"]

    def test_workspace_language_localizes_denials_without_changing_access(self):
        self.send("open", language="en")
        refusal = self.deny("write_file", Path="projects/demo/other.md", Content="test")
        self.assertIn("Ask the lead", refusal)
        self.assertIn("robots-capability-request", refusal)
        self.assertNotIn("robots-capability-request",
                         self.deny("run_command", CommandLine="pwd > forbidden"))
        self.send("open", language="zh-CN")
        self.assertIn("向主负责人申请", self.deny("write_file", Path="projects/demo/other.md", Content="test"))
        self.assertEqual(self.send("inspect")["grants"], [])

    def request(self, capability="write_paths", scope=None, duration="session", turn="turn-1"):
        item = dict(capability=capability, scope=["projects/demo/other.md"] if scope is None else scope,
                    reason="核查出处", duration=duration)
        state = self.send("request", turnId=turn, assignment="assignment-1", items=[item])
        return next(r["requestId"] for r in state["requests"].values() if r["turnId"] == turn)

    def approve(self, req, **changes):
        return self.send("decide", turnId="lead-1", requestId=req, decision="approve", **changes)

    def test_native_role_validation_and_old_editor_keep_policy(self):
        old = {**self.role, "notes":"审读"}
        self.assertEqual(fields_for(old), old)
        legacy = {k:v for k,v in old.items() if k not in ("notes", "guardrail")}
        self.assertEqual(fields_for(legacy, old), old)
        self.assertEqual(fields_for(legacy), legacy)
        for engine in ("claude", "copilot", "opencode", "pi", "antigravity"):
            self.assertEqual(fields_for({**old, "engine":engine})["guardrail"], BASE)
        with self.assertRaises(Denied):
            fields_for({**old, "engine":"codex"})
        with self.assertRaises(Denied):
            fields_for({**old, "notes":"文"*401})
        for patch_value in (dict(writePaths=["../out"]), dict(writePaths=["/tmp/out"]), dict(writePaths=["a/**"]),
                            dict(writePaths=[".agents/hooks.json"]), dict(writePaths=["a"]*65),
                            dict(shellCommands=["bash -c id"]), dict(allowWebSearch=1), dict(allowMcpTools=["*"]),
                            dict(allowMcpTools=["paseo:*"]), dict(extra=True), dict(mode="allow")):
            with self.subTest(patch_value):
                with self.assertRaises(Denied):
                    validate_guardrail({**BASE, **patch_value})

    def test_launcher_isolated_config_and_fallback(self):
        config = self.gemini / "config/hooks.json"
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        for folder in [self.gemini, config.parent, self.file.parent]:
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        entry = json.loads(config.read_bytes())["robots-enforced"]["PreToolUse"][0]
        self.assertEqual(entry["matcher"], "*")
        self.assertIn("antigravity_hook.py", entry["hooks"][0]["command"])
        self.assertEqual(self.script("bad json", shell=True)["decision"], "deny")
        with patch.object(sys, "executable", "/missing-python"):
            self.assertEqual(self.script("{}", shell=True)["decision"], "deny")
        data = json.dumps(self.payload("write_file", Path="projects/demo/narration-draft.md", Content="OK"))
        self.assertEqual(self.script(data, shell=True), {"decision":"auto_approve"})
        for extra in ["--dangerously-skip-permissions", "--gemini-dir", "--agent"]:
            with self.assertRaises(Denied):
                guard.launch([str(self.home), "x", "x", str(self.cwd), "/bin/sh", "acp", extra])
        (self.cwd / ".agents").mkdir()
        (self.cwd / ".agents/hooks.json").write_text("{}")
        with self.assertRaises(Denied):
            guard.prepare(self.home, self.b["agentId"], self.b["roleId"], self.cwd)

    def test_fail_closed_bad_json_context_and_file(self):
        for data in ("", "null", "}", '["bad"]', '{"toolCall":true,"toolCall":{}}',
                     json.dumps({**self.payload("search_web", query="q"), "cwd":"/"}),
                     json.dumps({**self.payload("search_web", query="q"), "workspacePaths":["/"]})):
            self.assertEqual(self.script(data)["decision"], "deny")
        data = json.dumps(self.payload("write_file", Path="projects/demo/narration-draft.md"))
        for key in self.env:
            with self.subTest(key):
                self.assertEqual(self.script(data, env={key:"/bad"})["decision"], "deny")
        raw = self.file.read_bytes()
        for content in (b"junk", b"{}", b"[]", raw.replace(b'"version":1', b'"version":2'),
                        raw.replace(b'"grants":[]', b'"grants":[{}]'), raw.replace(b'"agentId":"member-1"', b'"agentId":"other"')):
            self.file.write_bytes(content)
            self.assertEqual(self.script(data)["decision"], "deny")
        self.file.write_bytes(raw)
        self.file.chmod(0o644)
        self.assertEqual(self.script(data)["decision"], "deny")
        self.file.chmod(0o600)
        other = self.file.with_suffix(".old")
        self.file.rename(other)
        self.assertEqual(self.script(data)["decision"], "deny")
        self.file.symlink_to(other)
        self.assertEqual(self.script(data)["decision"], "deny")

    def test_oversized_tool_input_cannot_hide_trailing_bytes(self):
        allow = json.dumps(self.payload("write_file", Path="projects/demo/narration-draft.md", Content="OK"))
        self.assertEqual(self.script(allow.ljust(8 * 1024 * 1024 + 1) + "X")["decision"], "deny")
        reason = self.deny("invoke_subagent", Prompt="research")
        self.assertIn('"scope": ["invoke_subagent"]', reason)
        with self.assertRaises(Denied):
            self.request("mcp_tools", ["docs:write_file"])

    def test_real_argv_and_single_segment_paths(self):
        self.allow("read_file", Path=str(self.project / "source.md"))
        self.allow("write_file", Path=str(self.project / "narration-draft.md"), Overwrite=True, Content="hello")
        self.allow("edit_file", Path="projects/demo/reviews/abc.notes.md", Target="a", Replacement="b")
        for value in ("projects/demo/other.md", "projects/demo/reviews/nested/n.notes.md",
                      "projects/demo/nested/narration-draft.md", "../out", "/tmp/out", "projects/../config.json"):
            self.deny("write_file", Path=value)
        self.deny("edit_file", Path="projects/demo/narration-draft.md", TargetFile="/tmp/out")
        reason = self.deny("edit_file", Path="projects/demo/source.md")
        self.assertIn("robots-capability-request", reason)
        self.assertIn("write_paths", reason)

    def test_symlink_hardlink_dangling_and_protected_targets(self):
        target = self.project / "narration-draft.md"
        original = self.home / "config.json"
        original.write_text("untouched")
        for other in (original, self.home / "missing", self.project / "source.md"):
            target.symlink_to(other)
            self.deny("edit_file", Path=str(target))
            target.unlink()
        os.link(original, target)
        self.deny("write_file", Path=str(target))
        target.unlink()
        (self.cwd / "projects/link").symlink_to(self.home)
        self.deny("write_file", Path="projects/link/narration-draft.md")
        self.deny("run_command", CommandLine="./motion status link")
        for path in ("projects/link/config.json", "role-allowlist/bundle/index.server.ts", "motion", "sdk/cli.py",
                     str(original), str(self.file), ".paseo/config.json", ".agents/hooks.json"):
            with self.subTest(path):
                with self.assertRaises(Denied):
                    self.request(scope=[path])
        self.assertEqual(original.read_text(), "untouched")

    def test_base_and_shell_injection(self):
        for cmd in ("./motion status demo", "./motion direct demo --shot s01", "./motion direct --brief '简短 介绍'",
                    "./motion plan demo", "./motion continuity demo"):
            self.allow("run_command", CommandLine=cmd, Cwd=str(self.cwd), WaitMsBeforeAsync=5000, toolSummary="status")
        self.deny("run_command", CommandLine="./motion status demo", Cwd="/tmp")
        self.deny("run_command", CommandLine="./motion status demo", Env={"PATH":"/tmp"})
        for suffix in (";id", " && true", " || true", " | cat", " > out", " >> out", " < in", " $(pwd)", " `pwd`",
                       "\nid", "\rid", " ../a", " /tmp", " ~/.paseo/config.json", " --output=x", " --help", " x #"):
            with self.subTest(suffix):
                with self.assertRaises(Denied):
                    command_argv("./motion status demo"+suffix)
        for command in ("eval true", "bash -c id", "sh -c id", "python -c pass", "env pwd", "curl example.org",
                        "./motion status2", "touch file", "printf test >out", "cat /tmp/file", "pwd && whoami"):
            with self.subTest(command):
                self.deny("run_command", CommandLine=command)
                with self.assertRaises(Denied):
                    self.request("shell_commands", [command])
        self.deny("run_command", CommandLine="pwd")
        self.approve(self.request("shell_commands", ["pwd"], "once"))
        self.allow("run_command", CommandLine="pwd")
        self.deny("run_command", CommandLine="pwd")

    def test_probed_names_mcp_web_and_nested_tools(self):
        for name in ("invoke_subagent", "define_subagent", "swarm", "run_workflow", "schedule", "manage_task",
                     "read_url_content", "send_command_input", "mcp_unknown_write", "unknown_tool"):
            self.deny(name, Prompt="q")
        self.deny("search_web", query="IANA")
        self.deny("call_mcp_tool", ServerName="robotprobe", ToolName="ping_probe", Arguments={"n":4})
        self.approve(self.request("mcp_tools", ["robotprobe:*"]), scope=["robotprobe:ping_probe"])
        self.allow("call_mcp_tool", ServerName="robotprobe", ToolName="ping_probe", Arguments={"n":4})
        self.deny("call_mcp_tool", ServerName="robotprobe", ToolName="ping_probe", Arguments={"path":str(self.file)})
        self.deny("call_mcp_tool", ServerName="robotprobe", ToolName="ping_probe", Arguments={"command":"pwd"})
        self.deny("call_mcp_tool", ServerName="robotprobe", ToolName="other", Arguments={})
        self.approve(self.request("web_search", [], turn="next"), scope=["IANA"], duration="task")
        self.allow("search_web", query="IANA")
        self.deny("search_web", query="unrelated")
        self.approve(self.request("subagents", [], turn="third"), scope=["invoke_subagent"])
        self.allow("invoke_subagent", Prompt="read")
        self.deny("run_workflow", Script="print(1)")
        self.deny("invoke_subagent", Prompt="read", Workspace="/tmp")

    def test_once_atomic_under_concurrent_hooks_and_no_replay(self):
        path = "projects/demo/other.md"
        grant = self.approve(self.request(), duration="once")["grants"][0]
        self.assertEqual(grant["remainingUses"], 1)
        with concurrent.futures.ThreadPoolExecutor(10) as pool:
            results = list(pool.map(lambda _:self.invoke("write_file", Path=path)["decision"], range(20)))
        self.assertEqual(results.count("auto_approve"), 1)
        self.assertEqual(results.count("deny"), 19)
        state = self.send("open")
        self.assertEqual(state["grants"], [])
        spent = state["retired"][grant["grantId"]]
        self.assertEqual(spent["remainingUses"], 0)
        self.assertIn("usedAt", spent)
        with self.assertRaises(Denied):
            self.approve(grant["requestId"])

    def test_binding_narrowing_batch_and_revoke(self):
        req = self.request(scope=["projects/*/other.md"], duration="task")
        self.assertEqual(req, self.request(scope=["projects/*/other.md"], duration="task"))
        for override in (dict(leadId="wrong"), dict(workspaceId="other"), dict(taskKey="other"),
                         dict(scope=["projects/demo/extra.md"]),dict(scope=[]),dict(duration="session")):
            with self.assertRaises(Denied):
                self.approve(req, **override)
        state = self.approve(req, scope=["projects/demo/other.md"])
        self.allow("write_file", Path="projects/demo/other.md")
        self.deny("write_file", Path="projects/other/other.md")
        self.send("revoke", grantId=state["grants"][0]["grantId"])
        self.deny("write_file", Path="projects/demo/other.md")
        good = dict(capability="web_search", scope=[], duration="task")
        with self.assertRaises(Denied):
            self.send("dispatch", assignment="bad", items=[good, dict(good, capability="mcp_tools", scope=["paseo:*"])])
        self.deny("search_web", query="anything")

    def test_task_completion_pending_followup_close_and_revoked_session(self):
        self.send("dispatch", assignment="a", items=[dict(capability="web_search", scope=[], duration="task"),
                  dict(capability="write_paths", scope=["note.md"], duration="session")])
        self.send("dispatch", assignment="b", items=[])
        self.send("finish", assignment="a")
        self.allow("search_web", query="first")
        req = self.request()
        self.send("finish", assignment="assignment-1")
        self.send("finish", assignment="b")
        self.allow("search_web", query="pending")
        self.send("decide", requestId=req, turnId="no", decision="deny", note="no")
        self.send("finish", assignment="assignment-1")
        self.deny("search_web", query="done")
        self.allow("write_file", Path="note.md")
        self.send("close")
        self.deny("write_file", Path="note.md")
        self.deny("read_file", Path="note.md")
        self.send("open")
        self.deny("write_file", Path="note.md")
        self.allow("read_file", Path="note.md")


if __name__ == "__main__":
    unittest.main()
