#!/usr/bin/env python3
"""Manage a local Paseo Robot using the same editor as its settings screen."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".paseo")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    candidates = commands.add_parser("candidates", help="read eligible sources and capability metadata")
    candidates.add_argument("--kind", choices=["skill", "mcp"])
    candidates.add_argument("--query", default="", help="filter names, descriptions, origins and tool names")
    for action in ("grant", "revoke", "register-skill", "register-mcp"):
        sub = commands.add_parser(action)
        sub.add_argument("--revision", required=True)
        if action.startswith("register"):
            sub.add_argument("path")
            if action == "register-mcp":
                sub.add_argument("name")
        else:
            sub.add_argument("profile")
            sub.add_argument("source")
            if action == "grant":
                sub.add_argument("--tool", action="append")
    for action in ("create", "update", "delete"):
        sub = commands.add_parser(action)
        sub.add_argument("--revision", required=True)
        if action != "create":
            sub.add_argument("profile")
        if action != "delete":
            sub.add_argument("--name", required=action == "create")
            sub.add_argument("--category", required=action == "create")
            sub.add_argument("--model", required=action == "create")
            sub.add_argument("--prompt-file", type=Path)
            sub.add_argument("--thinking", help="Paseo thinking option ID, or default to reset")
            if action == "create":
                sub.add_argument("--engine", choices=("codex", "claude", "copilot", "opencode", "pi", "antigravity"), default="codex")
                sub.add_argument("--grants-file", type=Path, help='array of {"id":"source ID","tools":null or ["tool"]}')
        else:
            sub.add_argument("--confirm", required=True, help="repeat the exact profile ID")
    args = parser.parse_args()
    home = args.home.resolve(strict=True)
    base = home / "role-allowlist"

    def call(request):
        proc = subprocess.run([str(base / "editor-python"), "-I", str(base / "bundle/tools/editor.py"), str(home)],
                              input=json.dumps(request), text=True, capture_output=True, timeout=25, check=True)
        answer = json.loads(proc.stdout)
        if "error" in answer:
            raise ValueError(answer["error"])
        return answer["state"]

    state = call({"action": "read"})
    if args.action == "candidates":
        options = []
        for item in state["options"]:
            if item["error"] or (args.kind and item["kind"] != args.kind):
                continue
            metadata = [item["name"], item.get("description", ""), item.get("origin", ""), *item["tools"]]
            if args.query.casefold() in " ".join(metadata).casefold():
                options.append({k: item.get(k) for k in ("id", "kind", "name", "description", "origin", "path", "tools")})
        state = {"revision": state["revision"], "options": options, "warnings": state.get("warnings", [])}
    elif args.action != "list":
        if args.revision != state["revision"]:
            raise ValueError("版本已改变，请重新执行 list 并检查变更")
        if args.action in {"create", "update", "delete"}:
            role = None if args.action == "create" else next((r for r in state["profiles"] if r["id"] == args.profile), None)
            if args.action != "create" and not role:
                raise ValueError("未知角色 ID")
            request = {"action": args.action}
            if role:
                request["profile"] = role["id"]
            if args.action == "delete":
                if args.confirm != args.profile:
                    raise ValueError("确认 ID 必须与删除的角色一致")
            else:
                if args.action == "create" and args.engine != "codex" and args.grants_file:
                    raise ValueError("原生角色使用提供方权限，不能设置 Codex 白名单")
                fields = {k:(role or {}).get(k, "") for k in ("name", "category", "systemPrompt", "model")}
                fields["engine"] = role.get("engine", "codex") if role else args.engine
                if fields["engine"] != "codex" and not (base / "bundle/tools/native_roles.py").is_file():
                    raise ValueError("请先将主机 Robots 升级到 1.9.0 或更高版本")
                for key in ("name", "category", "model"):
                    if getattr(args, key) is not None:
                        fields[key] = getattr(args, key)
                if args.thinking is not None:
                    fields["thinkingOptionId"] = None if args.thinking == "default" else args.thinking
                if args.prompt_file is not None:
                    fields["systemPrompt"] = args.prompt_file.read_text()
                grants = (role or {}).get("grants", [])
                if args.action == "create" and args.grants_file is not None:
                    grants = json.loads(args.grants_file.read_text())
                    if not isinstance(grants, list) or any(
                        not isinstance(g, dict) or set(g) != {"id", "tools"} or not isinstance(g["id"], str)
                        or (g["tools"] is not None and not (isinstance(g["tools"], list) and g["tools"]
                            and all(isinstance(t, str) and t for t in g["tools"]))) for g in grants
                    ):
                        raise ValueError("授权清单必须是含 id 和 tools 的 JSON 数组")
                request.update(fields=fields, grants=grants)
        elif args.action.startswith("register"):
            request = {"action": "register", "kind": args.action.split("-")[1],
                       "path": args.path, "name": getattr(args, "name", "")}
        else:
            robot = next((r for r in state["profiles"] if r["id"] == args.profile), None)
            source = next((o for o in state["options"] if o["id"] == args.source), None)
            if not robot or not source:
                raise ValueError("未知的角色或来源 ID")
            grants = [g for g in robot["grants"] if g["id"] != args.source]
            if args.action == "grant":
                existing = next((g for g in robot["grants"] if g["id"] == args.source), {})
                grants.append({"id": args.source, "tools": args.tool or existing.get("tools")})
            request = {"action": "save", "profile": args.profile, "grants": grants}
        state = call({**request, "revision": args.revision})
    print(json.dumps(state, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
