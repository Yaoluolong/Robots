import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
import claude_guard
from capability_store import mutate, store_path
from native_tools import native_tool
from policy import Denied

ARGV = ["--output-format", "stream-json", "--verbose", "--input-format", "stream-json",
        "--model=claude-sonnet-4-5", "--permission-prompt-tool=stdio", "--setting-sources=user,project,local",
        "--permission-mode=default", "--allow-dangerously-skip-permissions",
        "--include-partial-messages", "--replay-user-messages"]


class ClaudeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.dir = self.home/"role-allowlist"
        self.dir.mkdir(mode=0o700)
        self.cwd = self.home/"project"
        self.cwd.mkdir()
        self.binding = dict(agentId="a", roleId="r", workspaceId="ws", leadId="lead",
                            engine="claude", provider="claude", taskKey="draft", cwd=str(self.cwd))
        guard = dict(mode="enforced",writePaths=["base.md"],shellCommands=["pwd"],
                     allowWebSearch=False,allowSubagents=False,allowMcpTools=[])
        (self.dir/"native-roles.json").write_text(json.dumps({"r":{"engine":"claude","guardrail":guard}}))
        mutate(self.home,dict(self.binding,op="open"))
        self.path = store_path(self.home,"a")
        self.env = dict(os.environ,ROBOTS_AG_HOME=str(self.home),ROBOTS_AG_AGENT_ID="a",
                        ROBOTS_AG_ROLE_ID="r",ROBOTS_AG_CWD=str(self.cwd),ROBOTS_AG_GRANTS_FILE=str(self.path))

    def command(self, name, args):
        cmd = claude_guard.settings()["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        payload = {"hook_event_name":"PreToolUse","cwd":str(self.cwd),"tool_name":name,"tool_input":args}
        reply = subprocess.run(cmd, shell=True, capture_output=True, text=True, input=json.dumps(payload),
                               env=self.env,cwd=self.cwd,timeout=10)
        self.assertEqual((reply.returncode,reply.stderr),(0,""))
        return json.loads(reply.stdout).get("hookSpecificOutput",{}).get("permissionDecision")

    def test_paseo_argv_and_disabled_bypass(self):
        result = claude_guard.arguments([*ARGV, "--resume=thread"])
        self.assertIn("--resume=thread",result)
        self.assertIn("--strict-mcp-config",result)
        self.assertNotIn("--allow-dangerously-skip-permissions",result)
        self.assertEqual(result[result.index("--setting-sources")+1],"")
        for arg in ("--bare", "--settings=/tmp/other", "--agent=other", "--unknown-option",
                    "--dangerously-skip-permissions","--permission-mode=bypassPermissions","--plugin-dir"):
            with self.assertRaises(Denied):
                claude_guard.arguments([*ARGV,arg])

    def test_hook_fallback_malformed_file_and_actual_calls(self):
        self.assertIsNone(self.command("Read",{"file_path":"base.md"}))
        self.assertEqual(self.command("Write",{"file_path":"base.md","content":"ok"}),"allow")
        self.assertEqual(self.command("Edit",{"file_path":"other.md"}),"deny")
        self.assertEqual(self.command("Bash",{"command":"pwd"}),"allow")
        self.assertEqual(self.command("Bash",{"command":"pwd > other"}),"deny")
        self.assertEqual(self.command("WebSearch",{"query":"test"}),"deny")
        self.assertEqual(self.command("Agent",{"prompt":"test"}),"deny")
        self.assertEqual(self.command("mcp__server__get_data",{}),"deny")
        with patch.object(sys,"executable","/missing-interpreter"):
            self.assertEqual(self.command("Bash",{"command":"pwd"}),"deny")
        self.path.write_text("broken")
        self.assertEqual(self.command("Bash",{"command":"pwd"}),"deny")

    def test_ambiguous_permission_requests_are_never_approved(self):
        for name, args, detail in (
                ("Read",{"path":"a"},{"type":"shell","command":"pwd"}),
                ("Bash",{"command":"pwd"},{"type":"shell","command":"ls"}),
                ("Bash",{"command":"pwd","env":{"PATH":"/other"}},{}),
                ("Write",{"file_path":"a","files":["other"]},{}),
                ("Edit",{"file_path":"a"},{"type":"write","filePath":"b"}),
                ("WebSearch",{"query":"a"},{"type":"search","query":"b"}),
                ("write",{"file_path":"a","targetPath":"b"},{}),
                ("write",{"path":"a","workingDirectory":"/tmp"},{}),
                ("Bash",{"command":"pwd","cwd":"."},{"type":"shell","command":"pwd","cwd":"/other"}),
                ("Read",{"path":"safe"},{"type":"unknown","input":{"path":"other"}}),
                ("mcp",{"server":"one","ServerName":"two","tool":"list"},{}),
                ("mcp",{"server":"one","tool":"list","input":{"n":1},"arguments":{"n":2}},{}),
                ("mcp",{"server":"one","tool":"list"},{"server":"two","tool":"list"}),
                ("mcp__one__list",{"n":1},{"type":"mcp","tool":"other"}),
                ("mcp__one__list",{"n":1},{"type":"mcp","server":"two"}),
                ("mcp__one__list",{},{"type":"mcp","arguments":{"path":"other"}}),
                ("read",{"path":"a"},{"type":"mcp","tool":"write"}),
                ("Agent",{"isolation":"worktree"},{}),("not-known",{},{})):
            with self.subTest(name=name), self.assertRaises(Denied):
                native_tool(name,args,detail)
