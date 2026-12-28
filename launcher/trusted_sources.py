"""Resolve Codex delegations exclusively against the local editor's trusted catalog."""
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

from policy import Denied, checked_file, checked_skill, load_json, require, server_definition
from guardrail import check_mcp, folded, validate_scope

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from discovery import global_candidates
from skill_snapshots import freeze_ref


def source_id(entry):
    # Same opaque identifier as tools/editor.py. Never interpret a client path.
    return hashlib.sha256(json.dumps(entry, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def catalog(home):
    from capability_store import regular
    file = home / "role-allowlist" / "sources.json"
    registered = load_json(regular(file, private=False).read_bytes()) if os.path.lexists(file) else []
    require(isinstance(registered, list), "可信来源目录异常")
    entries, locations = {}, set()

    def add(item, discovered=False):
        require(set(item) == {"kind", "name", "ref"} and item["kind"] in ("skill", "mcp"), "来源格式异常")
        ref = item["ref"]
        location = (item["kind"], item["name"], ref["path" if item["kind"] == "skill" else "source"])
        # A fresh discovery hash must never repair a changed registered pin or
        # discard an administrator's tool limit for the very same definition.
        if discovered and location in locations:
            return
        locations.add(location)
        entries[source_id(item)] = item

    for entry in registered:
        add(entry)
    for kind, name, ref, _ in global_candidates()[0]:
        add(dict(kind=kind, name=name, ref=ref), True)
    return entries


def skill_name(data):
    header = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)", data.decode(), re.S)
    names = re.findall(r"^name:[ \t]*([^\r\n]+)", header[1], re.M) if header else []
    require(len(names) == 1 and names[0].strip(), "技能缺少唯一名称")
    return names[0].strip().strip("'\"")


def trusted_file(path):
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid in (0, os.getuid()) and not info.st_mode & 0o022,
            "来源文件的所有者或权限不可信")


def resolve_pins(home, capability, scope, entries=None):
    require(capability in ("skills", "mcp_tools") and scope, "Codex 仅允许申请技能或精确 MCP 工具")
    validate_scope(capability, scope)
    if entries is None:
        entries = catalog(home)
    kind = "skill" if capability == "skills" else "mcp"
    wanted = {token.split(":")[0] for token in scope}
    matches = {key:[] for key in wanted}
    for ident, item in entries.items():
        if item["kind"] != kind:
            continue
        ref, name = item["ref"], item["name"]
        if kind == "skill":
            try:
                path, data = checked_file(ref, "path")
                require(path.name == "SKILL.md", "技能文件类型不符")
                trusted_file(path)
                name = skill_name(data)
            except (Denied, OSError, ValueError):
                continue
        for key in {name, ident} & wanted:
            if re.fullmatch(r"[0-9a-f]{64}", key) and key != ident:
                continue
            matches[key].append((ident, name, ref))

    pins = {}
    for token in scope:
        key, _, tool = token.partition(":")
        require(len(matches[key]) == 1, "来源缺失、摘要不符或重名，请使用已验证的唯一来源 ID")
        ident, name, ref = matches[key][0]
        if kind == "skill":
            ref = freeze_ref(home / "role-allowlist", ref)
            _, data = checked_skill(ref)
            require(skill_name(data) == name, "技能名称已变化")
        else:
            require(tool and tool != "*" and folded(name) not in {"paseo", "robots", "codex-role-allowlist",
                    "node_repl", "shell", "terminal", "filesystem", "computer_use"}, "不可转授控制面或整台服务器")
            validate_scope("mcp_tools", [name + ":" + tool])
            check_mcp(tool, {}, home, ())
            ref = dict(ref, tools=[tool])
            path, _ = server_definition(name, ref)
            trusted_file(path)
        pins[token] = dict(id=ident, name=name, ref=ref)
    return pins
