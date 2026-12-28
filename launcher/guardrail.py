"""Shared native guardrails for role configuration, hooks and Paseo permission requests."""
import fnmatch
import os
import re
import shlex
import stat
import unicodedata
from pathlib import Path

from policy import Denied, require

CAPABILITIES = ("write_paths", "shell_commands", "web_search", "subagents", "mcp_tools")
DURATIONS = ("once", "task", "session")
KEYS = dict(zip(CAPABILITIES, ("writePaths", "shellCommands", "allowWebSearch", "allowSubagents", "allowMcpTools")))
SUBAGENTS = {"invoke_subagent", "define_subagent", "swarm", "schedule"}
MOTION = {"status", "direct", "plan", "continuity"}
# Unrestricted programs, interpreters and programs with output/exec options are
# not delegable. Match argv tokens, never text prefixes or a shell expression.
READ_COMMANDS = {"pwd", "echo", "printf", "cat", "ls", "head", "tail", "wc"}
MCP = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}:(?:\*|[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119})")
SHELL_CHARS = re.compile(r"""[\x00-\x1f\x7f;&|<>`$\\!#~*?{}()\[\]]""")
# These paths are loaded as programs/configuration, not project deliverables.
RESERVED = {"role-allowlist", "runtime-grants", "antigravity-guards", "claude-guards", "runtime-skills", "node_modules",
            "__pycache__", "site-packages", "paseo.json", "paseo-plugin.json"}
CODE_SUFFIXES = {".py", ".pyc", ".pyo", ".pth", ".so", ".dylib", ".sh", ".command"}


def folded(value):
    return unicodedata.normalize("NFKC", value).casefold()


def safe_string(value, size=512):
    require(isinstance(value, str) and 0 < len(value) <= size and value == value.strip()
            and all(c.isprintable() for c in value), "范围为空、过长或包含控制字符")
    return value


def relative_pattern(value):
    safe_string(value)
    require(not any(c in value for c in "\\:[]{}~") and "**" not in value and ".." not in value,
            "写入范围只支持相对路径和单层 * 或 ?")
    for part in value.split("/"):
        name = folded(part)
        require(name and not name.startswith(".") and "/" not in name and name not in RESERVED,
                "禁止绝对路径、隐藏文件、启动配置和受保护目录")
    require(folded(value.split("/")[0]) not in {"motion", "sdk"} and
            Path(folded(value)).suffix not in CODE_SUFFIXES, "不可授予启动脚本或解释器代码写权限")
    return value


def matches(path, pattern):
    parts, patterns = path.split("/"), pattern.split("/")
    return len(parts) == len(patterns) and all(fnmatch.fnmatchcase(p, g) for p, g in zip(parts, patterns))


def checked_path(cwd, value, protected=(), *, write=False):
    """Reject aliases too, including dangling symlinks, hardlinks and special files."""
    safe_string(value, 4096)
    require(".." not in value.split("/") and "\\" not in value and not value.startswith("~"), "路径不能回退或展开")
    path = Path(value)
    if not path.is_absolute():
        path = cwd / path
    real = path.resolve(strict=False)
    require(real == path and real.is_relative_to(cwd), "路径越界或包含符号链接")
    for root in protected:
        require(not Path(folded(str(real))).is_relative_to(Path(folded(str(root)))), "系统保护路径不可授权")
    parent = cwd
    for part in real.relative_to(cwd).parts:
        parent /= part
        require(not parent.is_symlink(), "符号链接不可授权")
        if parent.exists():
            st = parent.stat()
            if parent == real and stat.S_ISREG(st.st_mode):
                require(st.st_nlink == 1, "硬链接不可授权")
            else:
                require(stat.S_ISDIR(st.st_mode) and not (write and parent == real), "目标不是普通文件")
    relative = real.relative_to(cwd).as_posix()
    if write:
        require("*" not in relative and "?" not in relative, "实际文件名不能包含通配符")
        relative_pattern(relative)
    return relative


def command_argv(value, cwd=None, protected=()):
    safe_string(value, 2048)
    require(not SHELL_CHARS.search(value) and not any(c.isspace() and c != " " for c in value),
            "禁止拼接、重定向、变量与命令替换")
    try:
        argv = shlex.split(value, posix=True)
    except ValueError:
        raise Denied("命令引号不完整") from None
    require(argv and len(argv) <= 32 and all(a and not a.startswith(("/", "-", "~")) or
            a in ("--brief", "--shot") for a in argv), "禁止路径逃逸或未知命令参数")
    require(all(".." not in a and "=" not in a and ":" not in a and
                not any(folded(p).startswith(".") or folded(p) in RESERVED for p in a.split("/"))
                for a in argv[1:] if a != "."), "禁止访问配置或越界路径")
    if argv[0] == "./motion":
        require(len(argv) >= 2 and argv[1] in MOTION, "仅允许 motion 的只读子命令")
        rest = argv[2:]
        if rest and rest[0] not in ("--brief", "--shot"):
            require(re.fullmatch(r"[\w][\w .-]{0,159}", rest[0]), "项目名必须为单个目录名")
            if cwd is not None:
                checked_path(cwd, "projects/" + rest[0], protected)
            rest = rest[1:]
        while rest:
            require(argv[1] == "direct" and len(rest) >= 2 and rest[0] in ("--brief", "--shot")
                    and "/" not in rest[1] and not rest[1].startswith("-"), "不支持此 motion 参数")
            rest = rest[2:]
        if cwd is not None:
            checked_path(cwd, "motion", protected)
            checked_path(cwd, "sdk", protected)
    else:
        require(argv[0] in READ_COMMANDS and (argv[0] != "pwd" or len(argv) == 1),
                "该程序可以绕过文件、网络或命令限制，禁止授权")
        for part in argv[1:]:
            require(not part.startswith("-") and re.fullmatch(r"[\w ./%-]+", part), "仅支持简单参数")
            if cwd is not None:
                checked_path(cwd, part, protected)
    return argv


def validate_scope(capability, scope, cwd=None, protected=()):
    require((capability in CAPABILITIES or capability == "skills") and isinstance(scope, list) and len(scope) <= 64, "能力或范围数量无效")
    require(all(isinstance(v, str) for v in scope) and len(set(scope)) == len(scope), "范围类型无效或重复")
    for value in scope:
        safe_string(value)
        if capability == "skills":
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value) and ".." not in value,
                    "仅可使用技能名称或已验证的来源 ID")
        elif capability == "write_paths":
            relative_pattern(value)
            if cwd is not None:
                # An existing alias anywhere in the static prefix invalidates the grant.
                prefix = []
                for part in value.split("/"):
                    if "*" in part or "?" in part:
                        break
                    prefix.append(part)
                if prefix:
                    checked_path(cwd, "/".join(prefix), protected, write=len(prefix) == len(value.split("/")))
        elif capability == "shell_commands":
            command_argv(value, cwd, protected)
        elif capability == "mcp_tools":
            require(MCP.fullmatch(value) and ".." not in value and folded(value.split(":")[0]) not in
                    {"paseo", "robots", "codex-role-allowlist", "node_repl", "shell", "terminal", "computer_use"}, "MCP 应为 server:tool 或 server:*，不可授予控制面")
        elif capability == "subagents":
            require(value in SUBAGENTS, "不可授予执行任意脚本的工作流或未知子代理工具")
        elif capability == "web_search":
            require(len(value) <= 256, "搜索词过长")
    return scope


def validate_guardrail(value):
    require(isinstance(value, dict) and set(value) == {"mode", *KEYS.values()}
            and value["mode"] in ("enforced", "off"), "护栏配置字段不完整或模式无效")
    for capability, key in KEYS.items():
        if capability in ("web_search", "subagents"):
            require(type(value[key]) is bool, "护栏开关必须是布尔值")
        else:
            validate_scope(capability, value[key])
    return value


def covers(capability, scope, target):
    if capability == "write_paths":
        return any(matches(target, pattern) for pattern in scope)
    if capability == "shell_commands":
        actual = command_argv(target)
        return any(actual[:len(prefix)] == prefix for prefix in map(command_argv, scope))
    if capability == "mcp_tools":
        return target in scope or target.split(":")[0] + ":*" in scope
    return not scope or target in scope


def narrow(capability, original, selected):
    if not selected:
        return not original
    # A replacement glob is allowed only verbatim. Comparing two wildcard strings
    # as filenames could accidentally widen access.
    return all(item in original or (not set(item).intersection("*?") and
               covers(capability, original, item)) for item in selected)


def classify(tool, cwd, protected):
    """Return (capability, normalized target). No implicit permission for unknown tools."""
    name, args = tool["name"], tool["args"]
    require(isinstance(name, str) and isinstance(args, dict), "无效的工具参数")
    if name in ("write_file", "edit_file"):
        key = "Path"
        allowed = {"Path", "Content", "Overwrite", "Description", "toolSummary"} if name == "write_file" else {
            "Path", "Target", "Replacement", "AllowMultiple", "ReplaceAll", "Description", "toolSummary"}
        require(set(args) <= allowed and key in args, "未知的写入参数")
        return "write_paths", checked_path(cwd, args[key], protected, write=True)
    if name == "run_command":
        require(set(args) <= {"CommandLine", "Cwd", "WaitMsBeforeAsync", "toolSummary", "SafeToAutoRun"},
                "未知的命令参数")
        if "Cwd" in args:
            require(checked_path(cwd, args["Cwd"], protected) == ".", "命令工作目录必须是当前工作区")
        command_argv(args["CommandLine"], cwd, protected)
        return "shell_commands", args["CommandLine"]
    if name == "search_web":
        require(set(args) <= {"query", "toolSummary"}, "搜索参数不明确")
        return "web_search", safe_string(args["query"], 4096)
    if name in SUBAGENTS:
        require(not any(k.lower() in {"cwd", "workspace", "workspacepath", "script", "scriptpath"} for k in args),
                "子代理不可改变工作区或执行脚本")
        return "subagents", name
    if name == "call_mcp_tool":
        server, tool_name = args["ServerName"], args["ToolName"]
        require(isinstance(server, str) and isinstance(tool_name, str) and tool_name != "*", "MCP 名称无效")
        target = server + ":" + tool_name
        validate_scope("mcp_tools", [target])
        require(set(args) <= {"ServerName", "ToolName", "Arguments", "toolSummary"} and
                isinstance(args.get("Arguments", {}), dict), "MCP 参数无效")
        check_mcp(tool_name, args.get("Arguments", {}), cwd, protected)
        return "mcp_tools", target
    if name in ("read_file", "view_file", "list_dir", "find_by_name", "grep_search", "view_file_outline",
                "view_code_item", "list_files", "search_files", "search_code", "command_status", "wait"):
        return None, name
    # run_workflow executes arbitrary Python. It cannot be delegated as a harmless
    # child session. Likewise never pass through arbitrary URLs, stdin or eager MCP.
    raise Denied("工具未获授权或能绕过护栏：" + name[:80])


def check_mcp(name, args, cwd, protected):
    # A grant selects an existing, trusted read-only server tool, not a second
    # execution channel. Never interpret a supplied command/script or output path.
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    require(not re.search(r"(^|[_.-])(write|edit|append|delete|remove|move|save|upload|download|exec\w*|"
                          r"shell|run|terminal|patch|apply|spawn|create|update|send|grant|chmod|symlink|"
                          r"install|browser|evaluate|call|invoke|dispatch|repl|javascript|python|bash|post|put|deploy)([_.-]|$)", words, re.I), "不可转授执行或修改型 MCP")
    def visit(value):
        if isinstance(value, dict):
            for k, v in value.items():
                require(folded(k) not in {"command", "script", "cmd", "code", "output", "destination", "env", "argv"},
                        "不可向 MCP 传递命令或输出位置")
                visit(v)
        elif isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, str):
            require(not any(t in folded(value) for t in ("..", "~", ".paseo", "role-allowlist", "runtime-grants",
                                                        "antigravity-guards", "claude-guards", "runtime-skills", "file:", "\\")), "MCP 参数涉及受保护位置")
            if value.startswith("/") or ("/" in value and "://" not in value):
                checked_path(cwd, value, protected)
    visit(args)
