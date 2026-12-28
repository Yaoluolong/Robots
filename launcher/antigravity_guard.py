"""Launch only the verified agy ACP transport under an agent-private configuration."""
import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
from policy import Denied, require
from antigravity_hook import FALLBACK
from capability_store import (atomic, check_binding, identifier, locked, policy_for, private_dir,
                                 regular, store_path)


def hook_command():
    hook = regular(ROOT / "launcher" / "antigravity_hook.py", private=False)
    command = shlex.join([sys.executable, "-IB", str(hook)])
    # User hooks fail open when a process dies. Even an interpreter start error
    # must be a successful shell command with a valid protojson denial.
    return (f"reply=$({command} 2>/dev/null) || reply=''; "
            "case \"$reply\" in " + """'{"decision":"auto_approve"}'|'{"decision":"allow"}'|'{"decision":"deny","reason":"ROBOTS_DENY:'*'"}') """
            """printf '%s\\n' "$reply" ;; *) printf '%s\\n' """ + shlex.quote(FALLBACK) + " ;; esac")


def prepare(home, agent_id, role_id, cwd):
    identifier(agent_id)
    identifier(role_id)
    require(home.is_absolute() and home.resolve(strict=True) == home and cwd.resolve(strict=True) == cwd
            and cwd.is_absolute() and cwd.is_dir(), "无效的工作区")
    # --include-default-customizations=false does NOT disable workspace hooks.
    # A second hook could change args after our verdict. Never execute one.
    for filename in ("hooks.json", "mcp_config.json", "settings.json", "config.json"):
        require(not os.path.lexists(cwd / ".agents" / filename), "工作区含有冲突的 .agents/" + filename)
    with locked(home, agent_id) as state:
        check_binding(state, {"engine":"antigravity", "agentId":agent_id, "roleId":role_id, "cwd":str(cwd)})
        require(not state["closed"] and policy_for(home, role_id) == state["baseGuardrail"], "基础护栏与角色不一致")
        root = private_dir(home / "role-allowlist" / "antigravity-guards", True)
        gemini = private_dir(root / agent_id, True)
        config = private_dir(gemini / "config", True)
        for path in (config / "mcp_config.json", config / "hooks.json", config / "config.json"):
            if os.path.lexists(path):
                regular(path)
        mcp = config / "mcp_config.json"
        require(not mcp.exists() or mcp.read_bytes().strip() in (b"", b"{}"), "检测到额外的 MCP 配置")
        hooks = {"robots-enforced": {"PreToolUse":[{"matcher":"*", "hooks":[
            {"type":"command", "command":hook_command(), "timeout":10}]}]}}
        atomic(config / "hooks.json", hooks)
        require(json.loads(regular(config / "hooks.json").read_bytes()) == hooks, "护栏写入失败")
    context = dict(ROBOTS_AG_HOME=str(home), ROBOTS_AG_AGENT_ID=agent_id, ROBOTS_AG_ROLE_ID=role_id,
                   ROBOTS_AG_GRANTS_FILE=str(store_path(home, agent_id)), ROBOTS_AG_CWD=str(cwd))
    return gemini, context


def launch(argv):
    home, agent_id, role_id, cwd, command, *args = argv
    os.umask(0o077)
    exe = Path(command)
    require(exe.is_absolute() and exe.name == "agy" and exe.is_file() and os.access(exe, os.X_OK)
            and exe.stat().st_uid in (0, os.getuid()) and not exe.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH)
            and args in (["acp"], ["acp", "--stdio"]), "拒绝非预期的 Antigravity 启动命令")
    require(Path.cwd() == Path(cwd), "工作区与启动目录不符")
    version = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=5, check=True)
    # New hook semantics require requalification, never a silent downgrade.
    require(version.stdout.strip() == "1.6.4", "此 agy 版本尚未验证硬护栏，请先重新运行隔离探针")
    gemini, context = prepare(Path(home), agent_id, role_id, Path(cwd))
    env = {k:v for k,v in os.environ.items() if not k.startswith("ROBOTS_AG_") and
           k not in ("BASH_ENV", "ENV", "ZDOTDIR", "PYTHONPATH", "PYTHONHOME")}
    env.update(context, PYTHONDONTWRITEBYTECODE="1")
    os.execve(command, [command, *args, "--gemini-dir", str(gemini), "--process-per-session",
                        "--include-default-customizations=false"], env)


if __name__ == "__main__":
    try:
        launch(sys.argv[1:])
    except Exception as exc:
        sys.exit("Robots Antigravity 启动已拒绝：" + (str(exc) if isinstance(exc, Denied) else type(exc).__name__))
