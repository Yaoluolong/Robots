"""Real pinned catalogs and live files, with no daemon, model or remote services."""
import asyncio
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "launcher"), str(ROOT / "tools")]
from capability_store import mutate, store_path
from codex_grants import CodexGrants, USE
from editor import option_id
from policy import Denied, Policy
from trusted_sources import resolve_pins, source_id


def save(path, data):
    path.write_text(json.dumps(data))
    path.chmod(0o600)


def pin(path, field):
    return {field:str(path), "sha256":hashlib.sha256(path.read_bytes()).hexdigest()}


class CodexGrantTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.directory = self.home / "role-allowlist"
        self.directory.mkdir(mode=0o700)
        self.cwd = self.home / "workspace"
        self.cwd.mkdir()
        self.skill = self.home / "local" / "SKILL.md"
        self.skill.parent.mkdir()
        self.skill.write_text("---\nname: drafting\ndescription: local fixture\n---\nSKILL_MARKER")
        self.skill.chmod(0o600)
        self.servers = self.home / "servers.json"
        definition = {"command":sys.executable, "enabled_tools":["first", "second", "third", "write_file"]}
        save(self.servers, {"mcpServers":{"library":definition, "paseo":definition}})
        self.source = self.directory / "sources.json"
        self.entries = [{"kind":"skill", "name":"", "ref":pin(self.skill, "path")},
            {"kind":"mcp", "name":"library", "ref":dict(pin(self.servers, "source"), limit=["first","second"])},
            {"kind":"mcp", "name":"paseo", "ref":pin(self.servers, "source")}]
        save(self.source, self.entries)
        self.policy_file = self.directory / "policy.json"
        save(self.policy_file, {"version":1, "codex":sys.executable, "roles":{"codex-test":{
            "profile":"test-role", "skills":[], "mcp":{"library":dict(pin(self.servers, "source"), tools=["first"])}}}})
        self.policy = Policy(self.policy_file,"codex-test")
        self.binding = dict(agentId="member",roleId="test-role",engine="codex",provider="codex-test",
                            leadId="lead",workspaceId="ws",taskKey="draft",cwd=str(self.cwd))
        self.file = store_path(self.home,"member")
        self.discover = self.enterContext(patch("trusted_sources.global_candidates",return_value=([], [])))
        self.mutate("open")
        self.mutate("dispatch", assignment="task", items=[])
        self.runtime = CodexGrants(self.policy,self.cwd,"member")

    def mutate(self, op, **data):
        return mutate(self.home, {**self.binding,"op":op,**data})

    def request(self, cap="skills", scope=None, turn="first"):
        items = [dict(capability=cap,scope=scope or ["drafting"],duration="session",reason="验收")]
        state = self.mutate("request",turnId=turn,assignment="task",items=items)
        return next(r["requestId"] for r in state["requests"].values() if r["turnId"] == turn)

    def approve(self, rid, **changes):
        return self.mutate("decide",requestId=rid,turnId="lead",decision="approve",**changes)

    def test_verified_ids_only_from_sources_or_discovery(self):
        for entry in self.entries:
            self.assertEqual(option_id(entry),source_id(entry))
        ident = option_id(self.entries[0])
        self.assertEqual(resolve_pins(self.home, "skills", [ident])[ident]["name"], "drafting")
        other = self.home/"second"/"SKILL.md"
        other.parent.mkdir()
        other.write_bytes(self.skill.read_bytes())
        self.discover.return_value = ([("skill","",pin(other,"path"),"test")],[])
        with self.assertRaises(Denied):
            self.request()
        self.approve(self.request(scope=[ident]))
        self.assertIn("SKILL_MARKER",self.runtime.skill(ident))
        save(self.source,[])
        with self.assertRaises(Denied):
            self.runtime.skill(ident)
        self.assertEqual(resolve_pins(self.home,"skills",["drafting"])["drafting"]["ref"]["path"],str(other))

    def test_unsigned_paths_wildcards_tool_limits_and_aliases_denied(self):
        for cap, value in (("skills",str(self.skill)),("skills","other"),("skills","."),("skills","a"*64),
                           ("write_paths","x.md"),("mcp_tools","library:*"),("mcp_tools","library:third"),
                           ("mcp_tools","library:write_file"),("mcp_tools","paseo:first"),
                           ("mcp_tools",option_id(self.entries[2])+":first")):
            with self.subTest(value=value), self.assertRaises(Denied):
                self.request(cap,[value])
        self.assertEqual(self.mutate("inspect")["requests"],{})

    def test_approval_does_not_repin_changed_source_or_drop_admin_limit(self):
        rid = self.request()
        self.skill.write_text(self.skill.read_text()+"changed")
        changed = pin(self.skill,"path")
        self.discover.return_value = ([("skill","",changed,"global"),
                                       ("mcp","library",pin(self.servers,"source"),"global")],[])
        with self.assertRaises(Denied):
            self.approve(rid)
        with self.assertRaises(Denied):
            self.request("mcp_tools",["library:third"])
        self.entries[0]["ref"] = changed
        save(self.source,self.entries)
        with self.assertRaises(Denied):
            self.approve(rid)
        self.assertEqual(self.mutate("inspect")["grants"],[])

    def test_mcp_narrowing_exact_tool_and_runtime_digest(self):
        rid = self.request("mcp_tools",["library:first","library:second"])
        state = self.approve(rid,scope=["library:second"],duration="once")
        pin_row = state["grants"][0]["pins"]["library:second"]
        self.assertEqual(pin_row["ref"]["tools"],["second"])
        wrapper = self.policy.runtime_view(server=("library",pin_row["ref"]))
        wrapper.verify()
        self.assertEqual(wrapper.servers["library"][1]["enabled_tools"],["second"])
        self.assertEqual(self.policy.servers["library"][1]["enabled_tools"],["first"])
        for invalid in [{"file":"../outside"},{"destination":"out"},{"code":"true"},{"path":"/.paseo/config.json"}]:
            with self.assertRaises(Denied):
                asyncio.run(self.runtime.mcp("library:second",invalid))
        with self.runtime.state() as live:
            with self.assertRaises(Denied):
                self.runtime.select(live,"mcp_tools","library:first")
        self.servers.write_bytes(self.servers.read_bytes()+b"\n")
        with self.assertRaises(Denied):
            wrapper.verify()
        with self.assertRaises(Denied):
            asyncio.run(self.runtime.mcp("library:second",{}))

    def test_scope_and_grant_file_tampering_never_accept_arbitrary_sources(self):
        state = self.approve(self.request())
        forged = self.home/"forged"/"SKILL.md"
        forged.parent.mkdir()
        forged.write_bytes(self.skill.read_bytes()+b"\n")
        state["grants"][0]["pins"]["drafting"]["ref"]=pin(forged,"path")
        save(self.file,state)
        with self.assertRaises(Denied):
            self.runtime.overlay()
        with self.assertRaises(Denied):
            self.runtime.skill("drafting")
        with self.assertRaises(Denied):
            CodexGrants(self.policy,self.home,"member")
        self.file.write_bytes(b"{bad")
        with self.assertRaises(ValueError):
            self.runtime.overlay()

    def test_once_skill_is_not_consumed_by_list_and_is_atomic_on_selection(self):
        self.approve(self.request(),duration="once")
        overlay = self.runtime.overlay()
        overlay.verify()
        path = next(iter(overlay.skills))
        self.assertNotEqual(path,self.skill)
        self.assertEqual(path.stat().st_mode & 0o777,0o400)
        selection = dict(type="skill",path=str(path),name="drafting")
        with self.assertRaises(Denied):
            self.runtime.admit_inputs([selection,selection])
        self.assertEqual(len(self.mutate("inspect")["grants"]),1)
        self.runtime.admit_inputs([selection])
        self.assertEqual(self.runtime.overlay().skills,{})
        with self.assertRaises(Denied):
            self.runtime.skill("drafting")
        self.assertEqual(next(iter(self.mutate("inspect")["retired"].values()))["endedBy"],"used")

    def test_dynamic_protocol_validates_thread_revoke_task_and_close(self):
        def call(thread="thread",**args):
            return asyncio.run(self.runtime.dynamic(dict(threadId=thread,tool=USE,arguments={
                "capability":"skills","target":"drafting",**args}),{"thread"}))
        state = self.approve(self.request())
        self.assertFalse(call("foreign")["success"])
        self.assertFalse(call(path=str(self.skill))["success"])
        self.assertTrue(call()["success"])
        self.mutate("revoke",grantId=state["grants"][0]["grantId"])
        self.assertFalse(call()["success"])
        self.approve(self.request(turn="more"),duration="task")
        self.mutate("finish",assignment="task")
        self.assertFalse(call()["success"])
        self.approve(self.request(turn="session"))
        self.mutate("close")
        self.assertFalse(call()["success"])

    def test_mcp_pinned_by_source_id_and_removed_catalog_invalidates_grant(self):
        target = source_id(self.entries[1])+":second"
        state = self.approve(self.request("mcp_tools",[target]))
        self.assertEqual(state["grants"][0]["pins"][target]["name"],"library")
        save(self.source,[])
        with self.assertRaises(Denied):
            asyncio.run(self.runtime.mcp(target,{}))
