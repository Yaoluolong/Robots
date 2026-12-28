"""Pin the CLI settings source for marked Claude Code sessions only."""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
from policy import Denied, require
from capability_store import (atomic, check_binding, identifier, locked, policy_for, private_dir, regular, store_path)
from claude_hook import FALLBACK, response


def settings():
    hook = regular(ROOT / "launcher" / "claude_hook.py", private=False)
    call = shlex.join([sys.executable, "-IB", str(hook)])
    deny = response("deny", "ROBOTS_DENY:").split("ROBOTS_DENY:")[0] + "ROBOTS_DENY:"
    cmd = (f"reply=$({call} 2>/dev/null) || reply=''; case \"$reply\" in "
           f"'{response('allow')}'|'{{}}'|'{deny}'*'\"}}}}') printf '%s\\n' \"$reply\" ;; "
           f"*) printf '%s\\n' {shlex.quote(FALLBACK)} ;; esac")
    return {"hooks":{"PreToolUse":[{"matcher":"*", "hooks":[{"type":"command","command":cmd,"timeout":10}]}]}}


def arguments(args):
    # Paseo uses the Claude SDK. Preserve model, streaming and continuation
    # flags, but never inherit a user/project hook, plugin directory or bypass.
    flags = {"--verbose", "--include-partial-messages", "--replay-user-messages", "--fork-session",
             "--include-hook-events", "--no-session-persistence", "--no-chrome", "--disable-slash-commands",
             "--print", "-p", "--continue", "--exclude-dynamic-system-prompt-sections"}
    values = {"--model", "--system-prompt", "--append-system-prompt", "--resume", "--session-id", "--effort",
              "--max-thinking-tokens", "--max-turns", "--fallback-model", "--betas", "--mcp-config",
              "--input-format", "--output-format", "--permission-prompt-tool", "--setting-sources",
              "--permission-mode", "--name", "--tools", "--disallowed-tools", "--disallowedTools"}
    keep, seen = [], {}
    it = iter(args)
    for arg in it:
        key, sep, value = arg.partition("=")
        if arg in ("--allow-dangerously-skip-permissions", "--strict-mcp-config"):
            continue
        if arg in flags:
            keep.append(arg)
            continue
        require(key in values and key not in seen, "未知或重复的 Claude 启动参数")
        if not sep:
            value = next(it, None)
            require(value is not None and not value.startswith("-"), "缺少 Claude 启动参数")
        seen[key] = value
        if key in ("--permission-mode", "--setting-sources"):
            continue
        keep.extend([arg] if sep else [arg, value])
    require(seen.get("--permission-mode", "default") == "default"
            and seen.get("--input-format") == seen.get("--output-format") == "stream-json"
            and seen.get("--permission-prompt-tool") == "stdio", "非预期的 Claude SDK 启动模式")
    return [*keep, "--setting-sources", "", "--strict-mcp-config", "--permission-mode", "default"]


def launch(argv):
    home, agent_id, role, cwd, command, *args = argv
    home, cwd, exe = Path(home), Path(cwd), Path(command)
    os.umask(0o077)
    require(exe.is_absolute() and exe.name == "claude" and not exe.stat().st_mode & 0o022 and
            exe.stat().st_uid in (0, os.getuid()) and Path.cwd() == cwd, "Claude 命令或目录异常")
    version = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=6, check=True)
    require(version.stdout.strip().split()[0] == "2.1.197", "Claude 版本未通过隔离硬护栏验证")
    args = arguments(args)
    with locked(home, identifier(agent_id)) as state:
        check_binding(state, {"engine":"claude","agentId":agent_id,"roleId":role,"cwd":str(cwd)})
        require(not state["closed"] and policy_for(home, role, "claude") == state["baseGuardrail"], "Claude 策略异常")
        root = private_dir(home / "role-allowlist" / "claude-guards", True)
        path = private_dir(root / agent_id, True) / "settings.json"
        if os.path.lexists(path):
            regular(path)
        policy = settings()
        atomic(path, policy)
        require(json.loads(regular(path).read_bytes()) == policy, "Claude 钩子写入失败")
    env = {k:v for k,v in os.environ.items() if k not in ("BASH_ENV", "ENV", "ZDOTDIR", "CLAUDE_CODE_SIMPLE",
           "CLAUDE_CODE_DISABLE_ALL_HOOKS", "CLAUDE_CODE_DISABLE_HOOKS", "PYTHONPATH", "PYTHONHOME")}
    env.update(ROBOTS_AG_HOME=str(home), ROBOTS_AG_AGENT_ID=agent_id, ROBOTS_AG_ROLE_ID=role,
               ROBOTS_AG_GRANTS_FILE=str(store_path(home, agent_id)), ROBOTS_AG_CWD=str(cwd))
    os.execve(command, [command, *args, "--settings", str(path)], env)


if __name__ == "__main__":
    try:
        launch(sys.argv[1:])
    except Exception as exc:
        sys.exit("Robots Claude 启动已拒绝：" + (str(exc) if isinstance(exc, Denied) else type(exc).__name__))
