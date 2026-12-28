"""Live grants for a bound Codex member. Explicit retrieval spends a one-use skill.
MCP additions run in a one-tool app-server, never in the persistent model process.
"""
import asyncio
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from capability_store import check_binding, identifier, locked, private_dir, protected_paths, regular, retire
from guardrail import check_mcp
from native import Native, plan, set_roots, verify
from policy import Denied, checked_skill, require
from trusted_sources import catalog, resolve_pins

USE = "robots_use_grant"
TOOL = {
    "type": "function", "name": USE, "deferLoading": False,
    "description": "Use an approved Robots skill or MCP tool. Target must be one of the approved scope strings.",
    "inputSchema": {"type": "object", "properties": {
        "capability": {"type": "string", "enum": ["skills", "mcp_tools"]},
        "target": {"type": "string"}, "arguments": {"type": "object"}},
        "required": ["capability", "target"], "additionalProperties": False},
}


class CodexGrants:
    def __init__(self, policy, cwd, agent_id):
        self.base, self.cwd = policy, cwd
        self.agent_id = identifier(agent_id)
        self.home = policy.file.parent.parent
        require(policy.file == self.home / "role-allowlist" / "policy.json", "invalid runtime policy location")
        self.binding = dict(agentId=agent_id, roleId=policy.role["profile"], cwd=str(cwd),
                            engine="codex", provider=policy.provider)
        self.paths = {}
        with self.state() as state:
            self.binding.update({k: state[k] for k in ("leadId", "workspaceId", "taskKey")})

    @contextmanager
    def state(self):
        self.base.verify()
        with locked(self.home, self.agent_id) as state:
            check_binding(state, self.binding)
            require(not state["closed"] and state["taskKey"] and not self.base.role.get("archived")
                    and state["baseGuardrail"]["policy"] == self.base.capabilities(),
                    "Codex grant binding expired; reopen this member")
            yield state

    def copy_skill(self, pin):
        # Codex does not re-enable an explicitly disabled global path on
        # extraRoots/set. Publish only the approved SKILL.md in a distinct root.
        source, data = checked_skill(pin["ref"])
        require(len(data) <= 4 * 1024 * 1024 and source.name == "SKILL.md", "invalid skill document")
        root = private_dir(self.base.file.parent / "runtime-skills", True)
        folder = private_dir(private_dir(root / self.agent_id, True) / pin["id"], True)
        path = folder / "SKILL.md"
        if not os.path.lexists(path):
            fd, tmp = tempfile.mkstemp(dir=folder)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                    os.fchmod(fd, 0o400)
                os.replace(tmp, path)
            finally:
                Path(tmp).unlink(missing_ok=True)
        regular(path)
        ref = {"path": str(path), "sha256": pin["ref"]["sha256"]}
        require(checked_skill(ref)[1] == data, "skill overlay digest mismatch")
        return path, ref

    def overlay(self):
        extras, paths, entries = {}, {}, None
        with self.state() as state:
            for grant in state["grants"]:
                if grant["capability"] != "skills":
                    continue
                if entries is None:
                    entries = catalog(self.home)
                verified = resolve_pins(self.home, "skills", grant["scope"], entries)
                require(verified == grant["pins"], "untrusted skill grant")
                for target, pin in verified.items():
                    if Path(pin["ref"]["path"]) in self.base.skills:
                        continue
                    path, ref = self.copy_skill(pin)
                    extras[path] = ref
                    paths[str(path)] = (target, pin)
            self.paths = paths
        return self.base.runtime_view(skills=extras)

    def select(self, state, capability, target, expected=None, consume=False):
        require(isinstance(target, str), "expected an exact approved target")
        for grant in sorted(state["grants"], key=lambda g: g["duration"] == "once"):
            if grant["capability"] != capability or target not in grant["scope"]:
                continue
            pin = resolve_pins(self.home, capability, [target])[target]
            require(pin == grant["pins"][target] and (expected is None or pin == expected),
                    "runtime source differs from approved pin")
            if consume and grant["duration"] == "once":
                retire(state, grant, "used")
            return pin
        raise Denied("ROBOTS_DENY: no active grant for this target; use robots-capability-request")

    def admit_inputs(self, inputs):
        # Commit all explicit selections together. Missing/revoked entries,
        # duplicates of a once grant or digest changes fail the entire turn.
        selected = [item for item in inputs if item.get("type") == "skill" and item["path"] in self.paths]
        if selected:
            with self.state() as state:
                for item in selected:
                    target, pin = self.paths[item["path"]]
                    require(item["name"] == pin["name"], "skill name mismatch")
                    self.select(state, "skills", target, expected=pin, consume=True)
                    self.copy_skill(pin)

    def skill(self, target):
        with self.state() as state:
            pin = self.select(state, "skills", target, consume=True)
            path, data = checked_skill(pin["ref"])
            return "Skill root: " + str(path.parent) + "\n" + data.decode()

    async def mcp(self, target, arguments):
        require(isinstance(arguments, dict) and isinstance(target, str) and ":" in target, "invalid MCP call")
        tool = target.split(":", 1)[1]
        check_mcp(tool, arguments, self.cwd, protected_paths(self.home))
        with self.state() as state:
            pin = self.select(state, "mcp_tools", target)
            name, ref = pin["name"], pin["ref"]
            if name in self.base.servers:
                require(self.base.servers[name][0] == Path(ref["source"]), "MCP server source collision")
            scoped = self.base.runtime_view(server=(name, ref))
        init = {"clientInfo":{"name":"robots", "version":"1"}, "capabilities":{"experimentalApi":True}}
        flags = await plan(scoped, self.cwd, ["app-server"], init)
        with self.state() as state:
            self.select(state, "mcp_tools", target, expected=pin)
        native = Native()
        await native.start(scoped, self.cwd, ["app-server"], flags)
        try:
            await native.call("initialize", init)
            await native.send({"method":"initialized", "params":{}})
            await set_roots(native, scoped)
            await verify(native, scoped, self.cwd)
            opened = await native.call("thread/start", {"cwd":str(self.cwd), "ephemeral":True,
                                       "sandbox":"read-only", "approvalPolicy":"never"})
            thread = opened["thread"]["id"]
            async with asyncio.timeout(20):
                while True:
                    page = await native.call("mcpServerStatus/list", {
                        "threadId":thread, "serverName":name, "detail":"full"})
                    require(len(page["data"]) == 1 and not page.get("nextCursor"), "ambiguous MCP inventory")
                    item = page["data"][0]
                    require(item["name"] == name and not item.get("pluginId") and not item.get("toolsError")
                            and set(item["tools"]) <= {tool}, "unexpected MCP inventory")
                    if item.get("runtimeStatus") == "connected":
                        require(tool in item["tools"], "approved tool is not available")
                        break
                    require(item.get("runtimeStatus") in ("notStarted", "starting"), "MCP unavailable")
                    await asyncio.sleep(0.1)
            await verify(native, scoped, self.cwd)
            with self.state() as state:
                self.select(state, "mcp_tools", target, expected=pin, consume=True)
            return await native.call("mcpServer/tool/call", {"threadId":thread, "server":name,
                                     "tool":tool, "arguments":arguments})
        finally:
            await native.close()

    async def dynamic(self, params, threads):
        try:
            require(params["threadId"] in threads and params["tool"] == USE and not params.get("namespace"),
                    "unbound dynamic call")
            args = params["arguments"]
            require(isinstance(args, dict) and set(args) <= {"target", "capability", "arguments"},
                    "unexpected dynamic tool arguments")
            if args["capability"] == "skills":
                require(args.get("arguments", {}) == {}, "unexpected skill arguments")
                text = self.skill(args["target"])
            else:
                require(args["capability"] == "mcp_tools", "unsupported capability")
                text = json.dumps(await self.mcp(args["target"], args.get("arguments", {})), ensure_ascii=False)
            success = True
        except Exception as exc:
            success = False
            text = "ROBOTS_DENY: " + (str(exc)[:320] if isinstance(exc, Denied) else "无法校验有效授权")
        return {"success":success, "contentItems":[{"type":"inputText", "text":text}]}
