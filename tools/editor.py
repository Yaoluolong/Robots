"""Local host-side role editor. Client requests select pins by opaque ID."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from policy import Denied, Policy, checked_file, load_json, require, server_definition
from paseo_skills import refresh as refresh_paseo_skills
sys.path.insert(0, str(Path(__file__).resolve().parent))
from configure import encode, replace
from profile_store import commit, finish
from discovery import global_candidates
from health import role_issue
from native_roles import fields_for, native_issue, read_native
from skill_snapshots import freeze_ref


def digest(data):
    return hashlib.sha256(data).hexdigest()


def option(kind, name, ref):
    return {"kind": kind, "name": name, "ref": {k: v for k, v in ref.items() if k != "tools"}}


def option_id(entry):
    return digest(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode())


def role_options(role):
    for ref in role["skills"]:
        yield option("skill", "", ref), None
    for name, ref in role["mcp"].items():
        yield option("mcp", name, ref), ref.get("tools")


def describe(entry):
    kind, ref = entry["kind"], entry["ref"]
    path = Path(ref["path" if kind == "skill" else "source"])
    name = path.parent.name if kind == "skill" else entry["name"]
    tools = []
    description = ""
    error = None
    try:
        if kind == "skill":
            _, data = checked_file(ref, "path")
            header = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)", data.decode("utf8"), re.S)
            title = re.search(r"^name:[ \t]*(.+)$", header[1], re.M) if header else None
            require(path.name == "SKILL.md" and title, "来源缺少有效的 SKILL.md 名称")
            name = title[1].strip().strip("'\"")
            summary = re.search(r"^description:[ \t]*(.*(?:\n[ \t]+[^\n]*)*)", header[1], re.M)
            if summary:
                description = " ".join(summary[1].strip().split()).strip("'\"")
                description = re.sub(r"^[>|][+-]?\s+", "", description)[:600]
        else:
            _, definition = server_definition(name, ref)
            tools = definition.get("enabled_tools", [])
    except Denied as issue:
        detail = str(issue)
        if detail.startswith("invalid stdio MCP"):
            error = "当前启动定义无法校验，请检查命令是否为可执行文件的绝对路径"
        elif detail.startswith("unsupported MCP fields"):
            error = "来源中已停用此服务器，或包含受管会话不支持的配置字段"
        else:
            error = "来源已变更、缺失或格式不受支持"
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        error = "来源已变更、缺失或格式不受支持"
    return {"id": option_id(entry), "kind": kind, "name": name, "path": str(path),
            "digest": ref["sha256"], "description": description, "tools": tools, "error": error}


GAME_PROFILES = {"gamedev-" + key for key in ("lead", "design", "gameplay", "presentation", "unit", "qa", "build")}


class Editor:
    def __init__(self, home):
        self.home = home
        self.directory = home / "role-allowlist"
        self.policy_path = self.directory / "policy.json"
        self.native_path = self.directory / "native-roles.json"
        self.catalog_path = self.directory / "sources.json"

    def read(self):
        for path in [self.directory, self.policy_path, self.catalog_path]:
            if path == self.catalog_path and not path.exists():
                continue
            require(path.resolve(strict=True) == path and path.stat().st_uid == os.getuid()
                    and not path.stat().st_mode & 0o022, "角色策略文件必须由当前用户控制")
        self.raw = self.policy_path.read_bytes()
        self.policy = load_json(self.raw)
        require(self.policy.get("version") == 1, "无法编辑此策略版本")
        source_data = self.catalog_path.read_bytes() if self.catalog_path.exists() else b"[]"
        self.options = {option_id(item): item for item in load_json(source_data)}
        roles = self.policy["roles"]
        for role in roles.values():
            for item, _ in role_options(role):
                self.options[option_id(item)] = item
        self.pins = self.options.copy()
        origins = {}
        discovered, warnings = global_candidates()
        for kind, name, ref, origin in discovered:
            item = option(kind, name, ref)
            key = option_id(item)
            self.options[key] = item
            origins.setdefault(key, origin)
        self.config_raw = (self.home / "config.json").read_bytes()
        self.config = config = load_json(self.config_raw)
        # Paseo omits default sections on a fresh host. Persist them only on an actual edit.
        config.setdefault("daemon", {}).setdefault("agentProfiles", [])
        config.setdefault("agents", {}).setdefault("providers", {})
        profiles = []
        for p in config["daemon"]["agentProfiles"]:
            provider = p["provider"]
            role = roles.get(provider)
            bound = role is not None and role["profile"] == p["id"]
            if bound and role.get("archived") is True:
                continue  # Retain the launcher for history, omit it from active Robots.
            command = config["agents"]["providers"].get(provider, {}).get("command", [])
            wired = (bound and len(command) == 4 and command[2:] == [str(self.policy_path), provider]
                     and command[1].endswith("/launcher/main.py")
                     and sum(q["provider"] == provider or q["id"] == p["id"]
                             for q in config["daemon"]["agentProfiles"]) == 1)
            grants = [{"id": option_id(item), "tools": tools} for item, tools in role_options(role)] if bound else []
            profiles.append({"id": p["id"], "name": p["name"], "provider": provider,
                             "category": (role or {}).get("category", "游戏开发" if p["id"] in GAME_PROFILES else "未分类"),
                             "model": p.get("model", ""), "systemPrompt": p.get("systemPrompt", ""),
                             **({"thinkingOptionId": p["thinkingOptionId"]} if p.get("thinkingOptionId") else {}),
                             "state": "managed" if wired else "unbound" if bound else "unmanaged", "grants": grants,
                             "issue": role_issue(self.home, provider, config=config, policy=self.policy) if wired else None})
        self.native_raw, self.native = read_native(self.native_path, config)
        # Snapshot the exact native file once, independent of presentation order
        # and transient provider availability reported by the daemon.
        self.revision = digest(b"\0".join((self.config_raw, self.raw, source_data, self.native_raw or b"",
                                          encode(profiles), encode(sorted(self.options)))))
        for ident, role in self.native.items():
            profiles.append(dict(role, id=ident, provider=role["engine"], state="native", grants=[],
                                 issue=native_issue(role["engine"], config)))
        self.profiles = profiles
        options = []
        snapshot_root = self.directory / "vendor/plugin-skills"
        for key, item in self.options.items():
            path = Path(item["ref"].get("path", ""))
            origin = "固定插件快照" if path.is_relative_to(snapshot_root) else origins.get(key, "已登记")
            options.append(dict(describe(item), origin=origin))
        return {"revision": self.revision, "profiles": profiles, "warnings": warnings,
                "options": sorted(options, key=lambda o: (o["kind"], o["name"], o["path"]))}

    def catalog(self):
        replace(self.catalog_path, encode(list(self.pins.values())))

    def register(self, request):
        path = Path(request["path"])
        kind = request["kind"]
        require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file(), "请输入来源文件的真实绝对路径")
        require(path.stat().st_size <= 8 * 1024 * 1024, "来源文件超过 8 MiB")
        if kind == "skill":
            require(path.name == "SKILL.md", "Skill 来源必须是 SKILL.md")
        else:
            require(kind == "mcp" and path.suffix in (".toml", ".json"), "请选择 TOML 或 JSON 来源")
        ref = {"path" if kind == "skill" else "source": str(path), "sha256": digest(path.read_bytes())}
        if kind == "skill":
            ref = freeze_ref(self.directory, ref)
        item = option(kind, "" if kind == "skill" else request["name"], ref)
        require(describe(item)["error"] is None, "来源校验失败，请核对文件、服务器名称和定义")
        self.pins[option_id(item)] = item
        self.catalog()

    def selections(self, request, role, provider):
        role = {**role, "skills": [], "mcp": {}}
        seen = set()
        skill_names = set()
        for selection in request["grants"]:
            key = selection["id"]
            require(key in self.options and key not in seen, "授权项不在当前可信来源目录内")
            seen.add(key)
            item = self.options[key]
            ref = item["ref"].copy()
            info = describe(item)
            require(info["error"] is None, f"请移除或重新登记已失效的来源：{info['path']}")
            tools = selection["tools"]
            if item["kind"] == "skill":
                require(tools is None, "Skill 不支持工具选择")
                require(info["name"] not in skill_names, "同名 Skill 只能选择一个来源")
                skill_names.add(info["name"])
                ref = freeze_ref(self.directory, ref)
                role["skills"].append(ref)
                item = option("skill", "", ref)
                key = option_id(item)
            else:
                require(item["name"] not in role["mcp"], "同名 MCP 只能选择一个来源")
                if tools is not None:
                    # A source without a static tool list may have an existing administrator-defined subset.
                    old = self.policy["roles"].get(provider, {}).get("mcp", {}).get(item["name"], {})
                    previous = old.get("tools", []) if option("mcp", item["name"], old) == item else []
                    choices = info["tools"] or previous
                    require(isinstance(tools, list) and tools and set(tools) <= set(choices), "工具超出该来源的范围")
                    ref["tools"] = sorted(tools)
                role["mcp"][item["name"]] = ref
            self.pins[key] = item
        return role

    def managed(self, ident):
        profile = next((p for p in self.profiles if p["id"] == ident), None)
        require(profile and profile["state"] == "managed", "角色不存在或尚未绑定启动入口")
        return profile

    def save(self, request):
        profile = self.managed(request["profile"])
        provider = profile["provider"]
        self.policy["roles"][provider] = self.selections(request, self.policy["roles"][provider], provider)
        data = encode(self.policy)
        # Run exactly the launcher's policy validator on the proposed bytes before replacing the live file.
        with tempfile.NamedTemporaryFile(dir=self.directory) as staged:
            staged.write(data)
            staged.flush()
            Policy(staged.name, profile["provider"])
        self.catalog()  # Keep pins available after the last role revokes them.
        replace(self.policy_path, data, self.raw)


    def profile_change(self, request):
        action = request["action"]
        ident = request.get("profile")
        fields = request.get("fields", {})
        current = self.native.get(ident)
        if current or (action == "create" and fields.get("engine", "codex") != "codex"):
            require(not request.get("grants"), "原生角色使用提供方权限，不能设置 Codex 白名单")
            if action == "delete":
                del self.native[ident]
            else:
                if action == "create":
                    ident = "robot-native-" + uuid.uuid4().hex
                    require(all(p["id"] != ident for p in self.profiles), "角色标识冲突，请重试")
                self.native[ident] = fields_for(fields, current)
            replace(self.native_path, encode(self.native), self.native_raw)
            return
        require(fields.get("engine", "codex") == "codex", "更换提供方请新建角色")
        require("guardrail" not in fields and "notes" not in fields, "仅原生角色支持这些字段")
        profiles = self.config["daemon"]["agentProfiles"]
        providers = self.config["agents"]["providers"]
        backup = self.directory / "previous-commands.json"
        old_backup = backup.read_bytes() if backup.exists() else None
        commands = load_json(old_backup) if old_backup else {}
        if action == "create":
            if not self.policy.get("codex") or (not self.policy["roles"] and not os.access(self.policy["codex"], os.X_OK)):
                require(not self.policy["roles"], "请先修复 Codex 启动配置")
                codex = shutil.which("codex")
                require(codex and os.path.isabs(codex), "创建 Codex 角色需要先安装 Codex CLI")
                self.policy["codex"] = codex
            suffix = uuid.uuid4().hex
            ident, provider = "robot-" + suffix, "robot-codex-" + suffix
            require(provider not in providers and all(p["id"] != ident for p in profiles), "角色标识冲突，请重试")
            native = {"id": ident, "provider": provider, "modeId": "auto-review"}
            profiles.append(native)
            providers[provider] = {"extends": "codex", "command": [sys.executable,
                str(self.directory / "bundle/launcher/main.py"), str(self.policy_path), provider]}
            commands[provider] = [self.policy["codex"]]
            self.policy["roles"][provider] = {"profile": ident, "skills": [], "mcp": {}}
        else:
            selected = self.managed(request["profile"])
            provider = selected["provider"]
            native = next(p for p in profiles if p["id"] == selected["id"])
        if action == "delete":
            profiles.remove(native)
            del providers[provider]
            del self.policy["roles"][provider]
            commands.pop(provider, None)
        else:
            fields = request["fields"]
            name, model, category = (fields[k].strip() for k in ("name", "model", "category"))
            require(0 < len(name) <= 120 and 0 < len(category) <= 80 and
                    re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}", model) and
                    isinstance(fields["systemPrompt"], str) and len(fields["systemPrompt"]) <= 65536, "名称、分类、模型或提示词无效")
            # The host's provider label may be customized independently of the role.
            if native.get("name") != name:
                providers[provider]["label"] = name
            native.update(name=name, model=model, systemPrompt=fields["systemPrompt"])
            if "thinkingOptionId" in fields:
                thinking = fields["thinkingOptionId"]
                if thinking is None:
                    native.pop("thinkingOptionId", None)
                else:
                    require(isinstance(thinking, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", thinking),
                            "思考强度 ID 无效")
                    native["thinkingOptionId"] = thinking
            role = self.selections(request, self.policy["roles"][provider], provider)
            self.policy["roles"][provider] = {**role, "category": category}
            with tempfile.NamedTemporaryFile(dir=self.directory) as staged:
                staged.write(encode(self.policy))
                staged.flush()
                Policy(staged.name, provider)
        self.catalog()
        commit(self.home, [("commands", backup, old_backup, commands),
                           ("policy", self.policy_path, self.raw, self.policy),
                           ("config", self.home / "config.json", self.config_raw, self.config)])


def main():
    home = Path(sys.argv[1]).resolve(strict=True)
    editor = Editor(home)
    require(editor.policy_path.exists(), "尚未准备角色策略，请先运行安装器的 prepare 和 bind")
    request = load_json(sys.stdin.buffer.read())
    with (editor.directory / ".install.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        finish(home)
        refresh_paseo_skills(editor.directory, locked=True)
        state = editor.read()
        if request["action"] != "read":
            require(request["revision"] == state["revision"], "配置已由其他窗口修改，请重新载入后再保存")
            if request["action"] == "register":
                editor.register(request)
            elif request["action"] == "save":
                editor.save(request)
            elif request["action"] in ("create", "update", "delete"):
                editor.profile_change(request)
            else:
                raise Denied("未知操作")
            state = editor.read()
        print(json.dumps({"state": state}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Denied as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(json.dumps({"error": f"无法读取或保存角色配置，请检查策略和来源文件（{type(error).__name__}）"}, ensure_ascii=False))
