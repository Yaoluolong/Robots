"""Claude Code PreToolUse, using the same locked decision as Antigravity."""
import json
import os
import signal
import sys
from pathlib import Path


def response(action, reason=None):
    body = {"hookEventName":"PreToolUse", "permissionDecision":action}
    if reason:
        body["permissionDecisionReason"] = reason
    return json.dumps({"hookSpecificOutput":body}, separators=(",", ":"), ensure_ascii=True)


FALLBACK = response("deny", "ROBOTS_DENY: guard unavailable; no action authorized")


def main():
    result = FALLBACK
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from policy import load_json, require
        from native_tools import native_tool
        from antigravity_hook import decide
        def timeout(*_):
            raise TimeoutError()
        signal.signal(signal.SIGALRM, timeout)
        signal.alarm(5)
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        require(len(raw) <= 8 * 1024 * 1024, "工具输入过大")
        payload = load_json(raw)
        require(payload["hook_event_name"] == "PreToolUse", "事件不匹配")
        reply = decide({"hookEventName":"PreToolUse", "cwd":payload["cwd"],
                        "toolCall":native_tool(payload["tool_name"], payload["tool_input"])}, os.environ, "claude")
        if reply["decision"] == "deny":
            result = response("deny", reply["reason"])
        elif reply["decision"] == "auto_approve":
            result = response("allow")
        elif reply["decision"] == "allow":
            result = "{}"  # Preserve Claude's normal read checks.
    except BaseException:
        result = FALLBACK
    finally:
        signal.alarm(0)
    print(result, flush=True)


if __name__ == "__main__":
    main()
