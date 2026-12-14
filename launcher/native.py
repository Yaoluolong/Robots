"""Small full-duplex transport. Only private control requests are consumed here."""
import asyncio
import json
from contextlib import suppress
from pathlib import Path

from policy import Denied, require, toml


# Disable alternate/live capability discovery, including automatic MCP installation.
# Pinned skills are still loaded by native UserInput::Skill and listed by skills/list.
FIXED = {
    "features.plugins": False, "features.remote_plugin": False, "features.apps": False,
    "features.skill_mcp_dependency_install": False, "features.skill_search": False,
    "features.multi_agent_v2": False, "features.multi_agent": False,
    "features.multi_environment_mcp": False, "features.mcp_connection_sharing": False,
    "skills.bundled.enabled": False, "skills.include_instructions": False,
}


class Native:
    async def start(self, policy, cwd, args, overrides, event=None):
        flags = []
        for key, value in {**FIXED, **overrides}.items():
            flags.extend(["-c", key + "=" + toml(value)])
        self.proc = await asyncio.create_subprocess_exec(policy.codex, *args, *flags,
            cwd=cwd, stdin=-1, stdout=-1, stderr=asyncio.subprocess.DEVNULL, limit=64 * 1024 * 1024)
        self.pending = {}
        self.event = event
        self.serial = 0
        self.reader = asyncio.create_task(self.read())

    async def send(self, msg):
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
        await self.proc.stdin.drain()

    async def read(self):
        try:
            async for line in self.proc.stdout:
                msg = json.loads(line)
                if "method" not in msg:
                    future = self.pending.get(msg.get("id"))
                    if future and not future.done():
                        future.set_result(msg)
                elif self.event:
                    await self.event(msg)
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(Denied("native app-server terminated"))

    async def request(self, method, params, *, timeout=35):
        self.serial += 1
        key = "role-" + str(self.serial)
        future = asyncio.get_running_loop().create_future()
        self.pending[key] = future
        try:
            await self.send({"id": key, "method": method, "params": params})
            return await asyncio.wait_for(future, timeout)
        finally:
            self.pending.pop(key, None)

    async def call(self, method, params):
        reply = await self.request(method, params)
        require("result" in reply, "Codex rejected verification RPC " + method)
        return reply["result"]

    async def close(self):
        if self.proc.returncode is None:
            with suppress(ProcessLookupError):
                self.proc.terminate()
        try:
            await asyncio.wait_for(self.proc.wait(), 3)
        except TimeoutError:
            self.proc.kill()
            await self.proc.wait()
        with suppress(Exception):
            await self.reader


async def set_roots(native, policy):
    await native.call("skills/extraRoots/set", {"extraRoots": [str(p.parent) for p in policy.skills]})


async def skill_list(native, cwd):
    response = await native.call("skills/list", {"cwds": [str(cwd)], "forceReload": True})
    require(isinstance(response, dict) and isinstance(response.get("data"), list),
            "incompatible Codex skills/list: missing skill catalog")
    entries = response["data"]
    require(len(entries) == 1 and isinstance(entries[0], dict)
            and isinstance(entries[0].get("cwd"), str) and Path(entries[0]["cwd"]).resolve() == cwd,
            "unexpected native skill scope")
    require(isinstance(entries[0].get("errors"), list) and isinstance(entries[0].get("skills"), list),
            "incompatible Codex skills/list: missing discovery diagnostics or skills")
    for skill in entries[0]["skills"]:
        require(isinstance(skill, dict) and isinstance(skill.get("name"), str)
                and isinstance(skill.get("path"), str) and isinstance(skill.get("enabled"), bool),
                "incompatible Codex skills/list: cannot verify native skill identity or enabled state")
    errors = entries[0]["errors"]
    require(not errors, f"unresolved native skill: {errors[0]['path'] if errors else ''}")
    return entries[0]


async def config(native, policy, cwd, dormant=None):
    response = await native.call("config/read", {"cwd": str(cwd), "includeLayers": True})
    require(isinstance(response, dict) and isinstance(response.get("layers"), list) and response["layers"],
            "missing native configuration layers")
    scoped = {name for name, ref in getattr(policy, "role", {}).get("mcp", {}).items() if ref.get("scope") == "definition"}
    for layer in response["layers"]:
        require(isinstance(layer, dict) and isinstance(layer.get("name"), dict)
                and isinstance(layer.get("config"), dict), "incompatible Codex config/read: malformed layer")
        where = layer["name"]
        kind = where.get("type")
        require(kind in {"user", "project", "system", "packagedDefaults", "sessionFlags",
                         "mdm", "enterpriseManaged", "legacyManagedConfigTomlFromMdm",
                         "legacyManagedConfigTomlFromFile"}, "unknown native configuration layer")
        if layer.get("disabledReason") is not None:
            # Codex can grant project trust while another Paseo session is opening.
            # Reserve names from dormant project layers using disabled inert transports.
            # A disabled-only TOML entry without a base transport fails to parse in 0.173.
            if dormant is not None and layer["name"]["type"] == "project":
                for name, entry in layer["config"].get("mcp_servers", {}).items():
                    require(isinstance(entry, dict), f"invalid dormant project MCP: {name}")
                    inert = {"url": "https://invalid.invalid"} if "url" in entry else {"command": "/usr/bin/false"}
                    dormant[name] = {**inert, "enabled": False}
            continue
        if kind in {"user", "system", "packagedDefaults", "legacyManagedConfigTomlFromFile", "project"}:
            locator = where.get("dotCodexFolder" if kind == "project" else "file")
            require(isinstance(locator, str) and Path(locator).is_absolute(),
                    f"unresolved source for native {kind} configuration")
        if kind == "mdm":
            require(where.get("domain") and where.get("key"), "unidentified MDM configuration")
        if kind == "enterpriseManaged":
            require(where.get("id"), "unidentified enterprise configuration")
        if kind == "sessionFlags":
            continue
        tables = layer["config"].get("mcp_servers", {})
        for name in policy.servers.keys() & tables.keys():
            source = where.get("file")
            if kind == "project":
                source = Path(where["dotCodexFolder"]) / "config.toml"
            require(source and Path(source).resolve() == policy.servers[name][0],
                    f"MCP source collision: {name} in {kind} layer")
            scoped.discard(name)
    require(not scoped, "pinned native MCP definition absent from active layers: " + ", ".join(sorted(scoped)))
    require(isinstance(response.get("config"), dict), "incompatible Codex config/read: missing effective configuration")
    return response["config"]


async def plan(policy, cwd, args, init):
    probe = Native()
    await probe.start(policy, cwd, args, {})
    try:
        await probe.call("initialize", init)
        await probe.send({"method": "initialized", "params": {}})
        await set_roots(probe, policy)
        dormant = {}
        conf = await config(probe, policy, cwd, dormant)
        skills = await skill_list(probe, cwd)
    finally:
        await probe.close()
    servers = {**dormant, **{name: {"enabled": False} for name in conf.get("mcp_servers", {})}}
    for name, (_, definition) in policy.servers.items():
        if policy.role["mcp"][name].get("scope") == "definition":
            # Native loads its own pinned configuration, including private env values.
            # Only the narrowed tool selection and cwd need compatible CLI overrides.
            servers[name] = {k: v for k, v in definition.items() if k in {"enabled_tools", "cwd"}}
            servers[name]["enabled"] = True
        else:
            servers[name] = {**definition, "enabled": True}
    rules = []
    for entry in skills["skills"]:
        path = Path(entry["path"])
        require(path.is_absolute(), f"unresolved native skill location: {path}")
        allowed = path in policy.skills
        rules.append({"path": entry["path"], "enabled": allowed})
    # Disable installed plugin packages individually as well as their discovery surfaces.
    runtime = {"shell_environment_policy.set.PLAYWRIGHT_MODULE": policy.role["playwrightModule"]} if "playwrightModule" in policy.role else {}
    return {**runtime, "mcp_servers": servers, "skills.config": rules,
            "plugins": {key: {"enabled": False} for key in conf.get("plugins", {})}}


async def verify(native, policy, cwd, *, require_disabled=()):
    policy.verify()
    conf = await config(native, policy, cwd)
    servers = conf.get("mcp_servers", {})
    enabled = {name for name, entry in servers.items() if entry.get("enabled", True)}
    for name in require_disabled:
        require(name not in policy.servers and servers.get(name, {}).get("enabled") is False,
                f"cannot verify disabled native MCP configuration: {name}")
    granted = set(policy.servers)
    require(enabled == granted, "effective Codex MCP names differ from the allowlist"
            f" (missing: {', '.join(sorted(granted - enabled)) or 'none'}"
            f"; unexpected: {', '.join(sorted(enabled - granted)) or 'none'})")
    for name, (_, definition) in policy.servers.items():
        effective = servers[name]
        for key, value in definition.items():
            require(effective.get(key) == value, f"effective MCP field mismatch: {name}.{key}")
        require(not (effective.keys() - definition.keys() - {"enabled", "environment_id", "tool_timeout_sec", "args"}),
                f"unexpected merged MCP fields: {name}")
        require(effective.get("args", []) == definition.get("args", []), f"unexpected MCP arguments: {name}")
    for key, value in FIXED.items():
        table, field = key.split(".", 1)
        if "." in field:
            group, sub = field.split(".")
            actual = conf.get(table, {}).get(group, {}).get(sub)
        else:
            actual = conf.get(table, {}).get(field)
        require(actual == value, f"native capability setting mismatch: {key}")
    listing = await skill_list(native, cwd)
    listing["skills"] = [s for s in listing["skills"] if s["enabled"]]
    paths = {Path(s["path"]) for s in listing["skills"]}
    require(paths == policy.skills.keys(), "native enabled skill set differs from pins: " +
            ", ".join(str(p) for p in paths.symmetric_difference(policy.skills))[:450])
    names = [s["name"] for s in listing["skills"]]
    require(len(names) == len(set(names)), "ambiguous native skill name")
    return listing
