#!/usr/bin/env python3
"""Paseo Codex provider command. The native app-server owns threads, tools and auth."""
import asyncio
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

from native import Native, plan, set_roots, verify
from policy import Denied, Policy, require
from paseo_skills import refresh as refresh_paseo_skills


def verify_codex_version(version):
    # Version identifies the binary. Compatibility is determined by the native
    # source, configuration and catalog checks before any managed thread/turn.
    actual = version.decode("utf-8", errors="replace")
    require(re.fullmatch(r"codex-cli [0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?", actual),
            f"unrecognized Codex CLI version output: {actual!r}")


PROBES = {"model/list", "collaborationMode/list", "account/read", "account/rateLimits/read",
          "getAuthStatus", "getUserSavedConfig", "config/read", "configRequirements/read",
          "thread/list", "thread/read", "thread/loaded/list", "thread/turns/list", "thread/items/list",
          "experimentalFeature/list"}
OPEN = {"thread/start", "thread/resume", "thread/fork"}
SESSION = {"turn/start", "turn/steer", "turn/interrupt", "thread/archive", "thread/unarchive",
           "thread/inject_items", "thread/unsubscribe", "thread/rollback", "thread/compact/start", "thread/goal/set",
           "thread/goal/get", "thread/goal/clear", "thread/backgroundTerminals/list",
           "thread/backgroundTerminals/terminate", "mcpServerStatus/list", "mcpServer/tool/call",
           "mcpServer/resource/read"}
CONFIG_KEYS = {"approval_policy", "sandbox_mode", "sandbox_workspace_write", "web_search",
               "approvals_reviewer", "service_tier", "model_reasoning_effort", "features.network_proxy"}


def output(message):
    sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
    sys.stdout.buffer.flush()


def guard_params(params, policy):
    for key in ("dynamicTools", "selectedCapabilityRoots", "environments", "history", "path"):
        require(not params.get(key), f"unsupported capability override: {key}")
    if "config" not in params or params["config"] is None:
        return
    kept = {}
    for key, value in params["config"].items():
        if key == "mcp_servers" or key.startswith("mcp_servers."):
            # Paseo materializes out-of-policy internal/plugin transports in thread config.
            # The daemon-owned paseo registration is outside this policy. Reject unknown injections.
            names = value.keys() if key == "mcp_servers" else [key.split(".")[1]]
            for name in names:
                require(name not in policy.servers, f"Paseo MCP collides with pinned server: {name}")
                require(name == "paseo", f"unapproved Paseo MCP injection: {name}")
        elif key == "features" and isinstance(value, dict):
            for feature, setting in value.items():
                if feature == "multi_agent_v2" and setting is False:
                    continue
                require(feature == "network_proxy", f"unsupported provider feature: {feature}")
                kept["features.network_proxy"] = setting
        else:
            require(key in CONFIG_KEYS, f"unsupported provider config key: {key}")
            kept[key] = value
    params["config"] = kept


MCP_STARTUP_WAIT_SECONDS = 20
MCP_PENDING_STATES = {"notStarted", "starting"}


def empty_local_registration(item):
    return (all(item.get(k) is None for k in ("pluginId", "environmentId", "serverInfo",
                                              "serverCapabilities", "toolListMeta", "toolsError"))
            and item.get("tools") == {} and item.get("resources") == [] and item.get("resourceTemplates") == [])


class Bridge:
    def __init__(self, policy, args):
        self.policy = policy
        self.args = args
        role = os.environ.get("PASEO_ALLOWLIST_PROVIDER")
        cwd = os.environ.get("PASEO_ALLOWLIST_CWD")
        require(not (role or cwd) or (role == policy.provider and cwd and Path(cwd).is_absolute()),
                "Paseo role binding mismatch")
        self.managed = bool(cwd)
        self.cwd = Path(cwd or os.getcwd()).resolve(strict=True)
        self.native = None
        self.server_requests = set()
        self.threads = set()
        self.disabled_mcp = set()
        self.started = {}
        self.ready = False
        self.failure = None
        self.serial = asyncio.Lock()

    async def event(self, msg):
        if msg.get("method") == "thread/started":
            thread = msg["params"]["thread"]["id"]
            if thread not in self.threads:
                self.started[thread] = msg
                return
        if "id" in msg and "method" in msg:
            self.server_requests.add(msg["id"])
        output(msg)

    async def initialize(self, params):
        require(self.native is None, "duplicate initialize")
        init = {**params, "capabilities": {**(params.get("capabilities") or {}), "experimentalApi": True}}
        self.init = init
        overrides = await plan(self.policy, self.cwd, self.args, init) if self.managed else {}
        self.disabled_mcp = {name for name, entry in overrides.get("mcp_servers", {}).items()
                             if entry.get("enabled") is False}
        self.native = Native()
        await self.native.start(self.policy, self.cwd, self.args, overrides, self.event)
        result = await self.native.call("initialize", init)
        await self.native.send({"method": "initialized", "params": {}})
        if self.managed:
            await set_roots(self.native, self.policy)
            await verify(self.native, self.policy, self.cwd)
        self.ready = True
        return result

    def registration_status(self, item):
        name = item["name"]
        status = item.get("runtimeStatus")
        if status == "disabled":
            require(not any(item.get(k) for k in ("tools", "resources", "resourceTemplates")),
                    f"disabled server exposes capabilities: {name}")
            return status
        require(name in self.policy.servers and not item.get("pluginId"),
                f"unexpected native thread MCP: {name}")
        selected = self.policy.servers[name][1].get("enabled_tools")
        if selected:
            require(set(item["tools"]) <= set(selected), f"native tool restriction failed: {name}")
        if status in MCP_PENDING_STATES:
            return status
        require(status == "connected" and not item.get("toolsError"),
                f"cannot verify native thread MCP catalog: {name} ({status})")
        return status

    async def inventory_snapshot(self, thread, stale_disabled=None, *, require_present=()):
        cursor = None
        states = {}
        seen = set()
        cursors = set()
        while True:
            page = await self.native.call("mcpServerStatus/list", {"threadId": thread, "cursor": cursor})
            for item in page["data"]:
                name = item["name"]
                require(name not in seen, f"duplicate native thread MCP: {name}")
                seen.add(name)
                if name in require_present:
                    require(item.get("runtimeStatus") == "disabled" and empty_local_registration(item),
                            f"cannot confirm disabled thread MCP after refresh: {name}")
                # Codex returns a null status when the disk definition no longer matches the
                # thread's cached registration. Collect candidates only on the initial scan.
                if (stale_disabled is not None and name in self.disabled_mcp and name not in self.policy.servers
                        and "runtimeStatus" in item and item["runtimeStatus"] is None
                        and empty_local_registration(item)):
                    stale_disabled.add(name)
                    continue
                status = self.registration_status(item)
                if status != "disabled":
                    states[name] = status
            cursor = page["nextCursor"]
            if not cursor:
                break
            require(cursor not in cursors, "invalid native MCP pagination")
            cursors.add(cursor)
        require(seen.issuperset(require_present), "refreshed MCP inventory omitted a disabled server")
        require(states.keys() == self.policy.servers.keys(), "thread MCP inventory does not match role")
        return {name: status for name, status in states.items() if status in MCP_PENDING_STATES}

    async def inventory(self, thread):
        # Codex may return the thread before every MCP transport has connected.
        # Retry only a complete, policy-matching snapshot with pending servers.
        stale_disabled = set()
        pending = await self.inventory_snapshot(thread, stale_disabled)
        if stale_disabled:
            # Refresh only this managed app-server and never replay a model request. Require
            # an explicit disabled row for each changed registration after the refresh.
            await verify(self.native, self.policy, self.cwd, require_disabled=stale_disabled)
            await self.native.call("config/mcpServer/reload", {})
            await verify(self.native, self.policy, self.cwd, require_disabled=stale_disabled)
            pending = await self.inventory_snapshot(thread, require_present=stale_disabled)
        if not pending:
            return
        delay = 0.1
        try:
            async with asyncio.timeout(MCP_STARTUP_WAIT_SECONDS):
                for name in pending:
                    # Named discovery uses this thread's own transport, including
                    # a lazily initialized one. Only the full rescan admits it.
                    self.policy.verify()
                    page = await self.native.call("mcpServerStatus/list", {
                        "threadId": thread, "serverName": name, "detail": "full",
                    })
                    for item in page["data"]:
                        require(item["name"] == name, f"unexpected named MCP inventory for {name}")
                        self.registration_status(item)
                while pending:
                    await asyncio.sleep(delay)
                    self.policy.verify()
                    pending = await self.inventory_snapshot(thread)
                    delay = min(delay * 2, 1.0)
        except TimeoutError:
            states = ", ".join(f"{name} ({state})" for name, state in sorted(pending.items()))
            raise Denied(f"MCP startup timed out after {MCP_STARTUP_WAIT_SECONDS}s: {states}") from None

    async def skills(self, params):
        cwds = params.get("cwds") or [str(self.cwd)]
        try:
            require(len(cwds) == 1 and isinstance(cwds[0], str) and Path(cwds[0]).is_absolute(),
                    "expected a single absolute skill catalog cwd")
            target = Path(cwds[0]).resolve(strict=True)
            if self.managed:
                require(target == self.cwd, "skill lookup outside session cwd")
                listing = await verify(self.native, self.policy, target)
            else:
                # Paseo can open a separate draft/idle commands session without a launch hook.
                # Use its fixed provider ID for discovery, but never admit a thread in this process.
                flags = await plan(self.policy, target, self.args, self.init)
                draft = Native()
                await draft.start(self.policy, target, self.args, flags)
                try:
                    await draft.call("initialize", self.init)
                    await draft.send({"method": "initialized", "params": {}})
                    await set_roots(draft, self.policy)
                    listing = await verify(draft, self.policy, target)
                finally:
                    await draft.close()
            self.failure = None
        except Exception as exc:
            detail = str(exc) if isinstance(exc, Denied) else type(exc).__name__
            if self.managed:
                self.failure = detail
            # A JSON-RPC error here triggers a Paseo filesystem fallback that scans global skills.
            # Return a native empty catalog with a diagnostic and block further execution.
            listing = {"cwd": str(self.cwd), "skills": [], "errors": [{"path": str(self.policy.file),
                                                                         "message": detail}]}
        return {"result": {"data": [listing]}}

    async def handle(self, msg):
        method = msg["method"]
        params = msg.get("params") or {}
        if method == "initialize":
            return {"result": await self.initialize(params)}
        require(self.ready, "managed initialize did not complete")
        if method == "initialized":
            return None
        if method == "skills/list":
            return await self.skills(params)
        if method in PROBES:
            if method == "config/read" and self.managed:
                params["cwd"] = str(self.cwd)
            reply = await self.native.request(method, params)
            if method == "thread/loaded/list" and "result" in reply:
                reply["result"]["data"] = [t for t in reply["result"]["data"] if t in self.threads]
            return reply
        require(self.managed, "managed session needs the Paseo allowlist open hook")
        require(method in OPEN or method in SESSION, f"unsupported managed RPC: {method}")
        if self.failure:
            # A failed catalog lookup is recoverable only after full native/source validation.
            # Rechecks still reject changed grants; never clear the latch just to forward a turn.
            await verify(self.native, self.policy, self.cwd)
            self.failure = None
        if params.get("cwd"):
            require(Path(params["cwd"]).resolve() == self.cwd, "request cwd differs from Paseo launch")
        if method in OPEN or method in {"turn/start", "turn/steer"}:
            guard_params(params, self.policy)
            if params.get("runtimeWorkspaceRoots") is not None:
                require([Path(p).resolve() for p in params["runtimeWorkspaceRoots"]] == [self.cwd],
                        "runtime workspace roots outside bound project")
            listing = await verify(self.native, self.policy, self.cwd)
            approved = {item["path"]: item["name"] for item in listing["skills"]}
            for item in params.get("input", []):
                if item["type"] in {"skill", "mention"}:
                    require(item["type"] == "skill" and approved.get(item["path"]) == item["name"],
                            "native skill or mention is outside this role")
            if method in OPEN:
                params["cwd"] = str(self.cwd)
                if approved:
                    lines = [f"- {item['name']} ({item['path']}): {item['description']}" for item in listing["skills"]]
                    params["developerInstructions"] = (params.get("developerInstructions") or "") + "\nAvailable role skills:\n" + "\n".join(lines)
                reply = await self.native.request(method, params)
                if "result" in reply:
                    thread = reply["result"]["thread"]["id"]
                    try:
                        await self.inventory(thread)
                        await verify(self.native, self.policy, self.cwd)
                    except Exception:
                        self.started.pop(thread, None)
                        raise
                    self.threads.add(thread)
                    if thread in self.started:
                        output(self.started.pop(thread))
                return reply
        thread = params.get("threadId")
        if method not in {"thread/archive", "thread/unarchive"}:
            require(thread in self.threads, "thread has not passed allowlist validation")
        if method == "thread/inject_items":
            for item in params["items"]:
                require(item.get("type") == "message" and item.get("role") == "developer"
                        and all(part.get("type") == "input_text" for part in item["content"]),
                        "unsupported Paseo instruction snapshot")
        if method in {"thread/goal/set", "thread/compact/start"}:
            await verify(self.native, self.policy, self.cwd)
        if method in {"turn/start", "turn/steer", "thread/goal/set", "thread/compact/start"}:
            await self.inventory(thread)
        if method.startswith("mcpServer"):
            self.policy.verify()
            if method == "mcpServerStatus/list":
                await self.inventory(thread)
                if params.get("serverName"):
                    require(params["serverName"] in self.policy.servers, "MCP server outside role")
                reply = await self.native.request(method, params)
                if "result" in reply:
                    reply["result"]["data"] = [s for s in reply["result"]["data"]
                                               if self.registration_status(s) == "connected"]
                return reply
            else:
                server = params.get("server")
                require(server in self.policy.servers and not any(params.get(k) for k in
                        ("environmentId", "target", "connectorId", "originCallId")), "MCP server outside role")
                enabled = self.policy.servers[server][1].get("enabled_tools")
                require(method != "mcpServer/tool/call" or enabled is None or params.get("tool") in enabled,
                        "MCP tool outside role")
        return await self.native.request(method, params, timeout=180)

    async def dispatch(self, msg):
        async with self.serial:
            try:
                reply = await self.handle(msg)
            except Exception as exc:
                detail = str(exc) if isinstance(exc, Denied) else type(exc).__name__
                reply = {"error": {"code": -32003, "message": f"{self.policy.provider} {msg.get('method')}: {detail}"}}
            if reply is not None and "id" in msg:
                output({**reply, "id": msg["id"]})

    async def run(self):
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=64 * 1024 * 1024)
        transport, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
        pending = set()
        try:
            while line := await reader.readline():
                msg = json.loads(line)
                if "method" not in msg:
                    require(msg.get("id") in self.server_requests, "unmatched server request")
                    self.server_requests.remove(msg["id"])
                    await self.native.send(msg)
                else:
                    task = asyncio.create_task(self.dispatch(msg))
                    pending.add(task)
                    task.add_done_callback(pending.discard)
        finally:
            transport.close()
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            if self.native:
                await self.native.close()


async def main():
    require(len(sys.argv) >= 4, "expected policy, provider and Codex command")
    refresh_paseo_skills(Path(sys.argv[1]).parent)
    policy = Policy(sys.argv[1], sys.argv[2])
    args = sys.argv[3:]
    if args[:1] == ["--bound-command"]:
        require(len(args) >= 7 and args[1] == os.environ.get("PASEO_ALLOWLIST_CWD")
                and Path(args[2]).resolve() == Path(sys.executable).resolve()
                and Path(args[3]).resolve() == Path(__file__).resolve()
                and args[4:6] == sys.argv[1:3], "Paseo launched a different provider command; reload its configuration")
        args = args[6:]
    version = subprocess.run([policy.codex, "--version"], capture_output=True, timeout=8, check=True).stdout.strip()
    verify_codex_version(version)
    if args in (["--version"], ["-V"], ["features", "list"]):
        os.execv(policy.codex, [policy.codex, *args])
    require(args in (["app-server"], ["app-server", "--enable", "goals"]), "unsupported provider launch arguments")
    job = asyncio.current_task()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, job.cancel)
    await Bridge(policy, args).run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (asyncio.CancelledError, BrokenPipeError):
        pass
    except Exception as exc:
        print("codex-role-allowlist:", str(exc) if isinstance(exc, Denied) else type(exc).__name__, file=sys.stderr)
        sys.exit(1)
