"""agy PreToolUse. Even an import/parse/timeout failure must emit a valid denial."""
import json
import os
import signal
import sys
from pathlib import Path

FALLBACK = '{"decision":"deny","reason":"ROBOTS_DENY: guard unavailable; no action authorized"}'


def deny(reason):
    return {"decision":"deny", "reason":"ROBOTS_DENY: " + reason}


def refusal(capability, target, base, english=False):
    scope = [target]
    item = dict(capability=capability, scope=scope, reason="说明任务所需的最小范围", duration="once")
    if english:
        item["reason"] = "Explain why this minimum scope is needed"
        return deny(f"{capability} is outside your permissions. Base scope {str(base)[:320]}. "
                    "Stop retrying. Ask the lead by ending your reply with this block and your reason.\n"
                    "```robots-capability-request\n" + json.dumps(item, ensure_ascii=False) + "\n```")
    return deny(f"{capability} 超出当前权限，基础范围 {str(base)[:320]}。请停止重试，向主负责人申请，"
                "在最终回复末尾单独输出（替换理由）：\n```robots-capability-request\n"
                + json.dumps(item, ensure_ascii=False) + "\n```")


def decide(payload, env, engine="antigravity"):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from policy import require
    from capability_store import check_binding, locked, private_dir, store_path
    home = Path(env["ROBOTS_AG_HOME"])
    cwd = Path(env["ROBOTS_AG_CWD"])
    agent_id = env["ROBOTS_AG_AGENT_ID"]
    require(Path(env["ROBOTS_AG_GRANTS_FILE"]) == store_path(home, agent_id), "授权文件路径不符")
    require(payload["hookEventName"] == "PreToolUse" and payload["cwd"] == str(cwd)
            and payload.get("workspacePaths", [str(cwd)]) == [str(cwd)], "工作区上下文不符")
    private_dir(home / "role-allowlist" / "runtime-grants")
    with locked(home, agent_id) as state:
        check_binding(state, {"engine":engine, "agentId":agent_id, "roleId":env["ROBOTS_AG_ROLE_ID"], "cwd":str(cwd)})
        require(not state["closed"], "会话已关闭")
        return evaluate(payload["toolCall"], state, home)


def evaluate(tool, state, home):
    from policy import Denied
    from guardrail import KEYS, classify, covers
    from capability_store import protected_paths, retire
    cwd = Path(state["cwd"])
    english = state.get("language") == "en"
    try:
        capability, target = classify(tool, cwd, protected_paths(home))
    except Denied as exc:
        if english:
            return deny("This action violates the system policy. A temporary grant cannot override it.")
        return deny(str(exc) + "。系统限制不可通过授权解除。")
    if capability is None:
        # Leave agy's built-in read protections intact.
        return {"decision":"allow"}
    base = state["baseGuardrail"][KEYS[capability]]
    if base is True or (isinstance(base, list) and covers(capability, base, target)):
        return {"decision":"auto_approve"}
    # Prefer a reusable grant. A one-use grant is spent at admission even if
    # the underlying operation subsequently fails. Commit before replying.
    for grant in sorted(state["grants"], key=lambda g: g["duration"] == "once"):
        if grant["capability"] == capability and covers(capability, grant["scope"], target):
            if grant["duration"] == "once":
                retire(state, grant, "used")
            return {"decision":"auto_approve"}
    if state["agentId"] == state["leadId"]:
        return deny("Leads cannot grant themselves access." if english else "主负责人不能向自己授权。")
    return refusal(capability, target, base, english)


def main():
    result = FALLBACK
    try:
        def timeout(*_):
            raise TimeoutError()
        signal.signal(signal.SIGALRM, timeout)
        signal.alarm(5)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from policy import load_json, require
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        require(len(raw) <= 8 * 1024 * 1024, "工具输入过大")
        payload = load_json(raw)
        reply = decide(payload, os.environ)
        result = json.dumps(reply, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except BaseException:
        result = FALLBACK
    finally:
        signal.alarm(0)
    print(result, flush=True)


if __name__ == "__main__":
    main()
