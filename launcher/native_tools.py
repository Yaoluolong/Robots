"""Normalize Claude tools and permission events without trusting free-form descriptions."""
import json
import re
from policy import Denied, require


def same_value(values, message):
    """Aliases are separate representations of one typed JSON value."""
    require(values and len({json.dumps(v, sort_keys=True, allow_nan=False) for v in values}) == 1, message)
    return values[0]


def mcp_call(inputs, server=None, tool=None, arguments=None):
    def choose(initial, keys, label, default=None):
        values = ([initial] if initial is not None else []) + [obj[k] for obj in inputs for k in keys if k in obj]
        if not values and default is not None:
            return default
        return same_value(values, "MCP " + label + "缺失或有歧义")

    return {"name":"call_mcp_tool", "args":{
        "ServerName":choose(server, ("ServerName","serverName","server","server_name"), "服务名"),
        "ToolName":choose(tool, ("ToolName","toolName","tool","tool_name"), "工具名"),
        "Arguments":choose(arguments, ("Arguments","arguments","input","params"), "参数", {}),
    }}


def native_tool(name, args, detail=None):
    tool = normalize(name, args, detail)
    kind = (detail or {}).get("type")
    expected = {"shell":{"run_command"}, "edit":{"edit_file","write_file"}, "write":{"write_file","edit_file"},
                "read":{"read_file"}, "search":{"read_file","search_web"}, "sub_agent":{"invoke_subagent"},
                "fetch":set(), "worktree_setup":set(), "plan":set(), "mcp":{"call_mcp_tool"}}
    if kind == "unknown" and "input" in detail:
        same_value([args, detail["input"]], "原始权限参数不一致")
    if kind in expected:
        require(tool["name"] in expected[kind], "权限详情与工具类型不一致")
    if kind == "search" and detail.get("toolName") == "web_search":
        require(tool["name"] == "search_web", "搜索类型不一致")
    return tool


def normalize(name, args, detail=None):
    require(isinstance(name, str) and isinstance(args, dict), "缺少工具名称或输入")
    detail = detail or {}
    require(isinstance(detail, dict), "工具详情无效")
    normalized = name.lower().replace("-", "_")
    if normalized in ("write", "edit", "write_file", "edit_file", "create_file", "replace_string_in_file",
                      "str_replace_editor", "file_write", "file_edit"):
        paths = [obj[k] for obj in (args, detail) for k in
                 ("file_path", "filePath", "path", "Path", "TargetFile", "target_file") if k in obj]
        same_value(paths, "写入路径缺失或有歧义")
        require(not (args.keys() | detail.keys()).intersection({
            "cwd", "Cwd", "workdir", "directory", "workingDirectory", "working_directory", "files",
            "patch", "destination", "edits", "new_path", "newPath", "targetPath", "moveTo", "move_to",
            "source", "output", "paths", "filePaths", "commands", "script"}), "复合写入未获授权")
        tool = "edit_file" if "edit" in normalized or "replace" in normalized else "write_file"
        return {"name":tool, "args":{"Path":paths[0]}}
    if normalized in ("run_command", "bash", "shell", "terminal", "execute", "run_shell_command",
                      "execute_command", "shell_command", "run_in_terminal"):
        commands = [obj[k] for obj in (args, detail) for k in ("CommandLine", "command", "cmd", "commandLine") if k in obj]
        same_value(commands, "命令缺失或有歧义")
        require(not any(obj.get(k) for obj in (args, detail) for k in ("env", "environment", "shell", "stdin", "input", "args", "commands",
                                              "dangerouslyDisableSandbox", "run_in_background", "background")),
                "不允许额外命令、环境或后台执行")
        cmd = {"CommandLine":commands[0]}
        dirs = [obj[k] for obj in (args, detail) for k in ("Cwd", "cwd", "working_directory",
                "workingDirectory", "workdir", "directory") if obj.get(k) is not None]
        require(not dirs or all(d == dirs[0] for d in dirs), "命令工作目录不一致")
        if dirs:
            cmd["Cwd"] = dirs[0]
        return {"name":"run_command", "args":cmd}
    if normalized in ("websearch", "web_search", "search_web", "searchweb"):
        require(not ("query" in args and "query" in detail) or args["query"] == detail["query"], "搜索词不一致")
        return {"name":"search_web", "args":{"query":args.get("query", detail.get("query"))}}
    if normalized in ("agent", "task", "delegate", "invoke_subagent", "subagent", "spawn_agent", "runsubagent"):
        require(not any(args.get(k) for k in ("isolation", "run_in_background", "mode", "permissions", "hooks", "settings")), "不允许切换工作区或后台派工")
        return {"name":"invoke_subagent", "args":args}
    if normalized in ("define_subagent", "swarm", "schedule"):
        return {"name":normalized, "args":args}
    if normalized in ("read", "read_file", "readfile", "view_file", "glob", "grep", "list_dir",
                      "list_directory", "ls", "find_by_name"):
        return {"name":"read_file", "args":args}
    if normalized in ("call_mcp_tool", "mcp", "mcp_tool"):
        fields = {"server", "serverName", "ServerName", "server_name", "tool", "toolName", "ToolName", "tool_name",
                  "Arguments", "arguments", "input", "params", "toolSummary"}
        require(set(args) <= fields, "未知 MCP 参数")
        # An unknown detail's input repeats the whole provider input, not the arguments.
        return mcp_call([args] if detail.get("type") == "unknown" else [args, detail])
    match = re.fullmatch(r"mcp__([A-Za-z0-9_.-]+?)__([A-Za-z0-9_.-]+)", name)
    if match and name.count("__") == 2:
        return mcp_call([detail], match[1], match[2], args)
    raise Denied("未知或高风险工具不可授予：" + name[:80])
