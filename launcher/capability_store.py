"""Single, locked store shared by the daemon and the one-use PreToolUse gate.

The JSON file is authoritative. Workspace metadata is a projection, never a
source of authority. Lock the stable sidecar (not the inode replaced on write).
"""
import datetime
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
from policy import Denied, Policy, load_json, require
from guardrail import DURATIONS, check_mcp, validate_guardrail, validate_scope, narrow, safe_string

LEVELS = {"antigravity":"hard-hook", "claude":"hard-hook", "codex":"codex-launcher",
          "copilot":"permission-gate", "opencode":"permission-gate", "pi":"permission-gate"}
IDENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
BINDING = ("workspaceId", "leadId", "agentId", "roleId", "taskKey", "cwd")
MAX_BYTES = 4 * 1024 * 1024


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def identifier(value):
    require(isinstance(value, str) and IDENT.fullmatch(value), "会话或角色标识无效")
    return value


def key(prefix, *parts):
    return prefix + hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()[:32]


def protected_paths(home):
    return (home / "role-allowlist", home / "config.json", Path.home() / ".paseo",
            Path.home() / ".gemini", ROOT)


def private_dir(path, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISDIR(st.st_mode)
            and st.st_uid == os.getuid() and not st.st_mode & 0o077, "受控目录权限或路径异常")
    return path


def regular(path, private=True):
    st = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(st.st_mode) and st.st_nlink == 1
            and st.st_uid == os.getuid() and not st.st_mode & (0o077 if private else 0o022)
            and st.st_size <= MAX_BYTES, "受控文件权限或路径异常")
    return path


def atomic(path, value):
    data = (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()
    require(len(data) <= MAX_BYTES, "运行时记录过大，已拒绝更新")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".robots-")
    try:
        with os.fdopen(fd, "wb") as output:
            os.fchmod(fd, 0o600)
            output.write(data)
            output.flush()
            os.fsync(fd)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def policy_for(home, role_id, engine="antigravity", provider=None):
    require(engine in LEVELS, "未支持的引擎")
    if engine == "codex":
        policy = Policy(home / "role-allowlist/policy.json", identifier(provider))
        require(policy.role["profile"] == role_id and not policy.role.get("archived"), "受管 Codex 绑定无效")
        return {"mode":"enforced", "policy":policy.capabilities()}
    path = home / "role-allowlist" / "native-roles.json"
    roles = load_json(regular(path, private=False).read_bytes())
    role = roles[identifier(role_id)]
    require(role["engine"] == engine and provider in (None, engine), "引擎不匹配")
    guardrail = validate_guardrail(role["guardrail"])
    require(guardrail["mode"] == "enforced", "此角色未开启硬护栏")
    return guardrail


def check_binding(state, binding):
    for k in (*BINDING, "engine", "provider"):
        if k in binding:
            require(state[k] == binding[k], "会话与授权绑定不匹配：" + k)


def validate_item(item, cwd=None, protected=()):
    require(item["duration"] in DURATIONS, "授权有效期无效")
    cap = item["capability"]
    scope = validate_scope(cap, item["scope"], cwd, protected)
    require(scope or cap in ("web_search", "subagents"), "申请范围不可为空")
    return item


def validate_state(s, agent_id):
    require(isinstance(s, dict) and type(s.get("version")) is int and s["version"] == 1 and
            s["agentId"] == agent_id and type(s["closed"]) is bool and isinstance(s["updatedAt"], str),
            "运行时文件版本、状态或身份异常")
    require(s.get("language", "zh-CN") in ("zh-CN", "en"), "授权通知语言无效")
    for k in BINDING[:-1]:
        if k == "taskKey":
            require(s[k] is None or re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", s[k]), "任务标识无效")
        else:
            identifier(s[k])
    cwd = Path(s["cwd"])
    require(cwd.is_absolute() and cwd.resolve(strict=True) == cwd and cwd.is_dir(), "工作区路径异常")
    require(s["engine"] in LEVELS and s["enforcement"] == LEVELS[s["engine"]], "引擎护栏层级不匹配")
    identifier(s["provider"])
    if s["engine"] == "codex":
        require(s["baseGuardrail"]["mode"] == "enforced" and
                s["baseGuardrail"]["policy"]["role"]["profile"] == s["roleId"], "Codex 基础护栏损坏")
    else:
        require(s["engine"] == s["provider"] and validate_guardrail(s["baseGuardrail"])["mode"] == "enforced",
                "没有固化的基础护栏")
    require(isinstance(s["grants"], list) and len(s["grants"]) <= 256 and
            all(isinstance(s[k], dict) for k in ("requests", "retired", "assignments")), "授权文件损坏")
    seen = set()
    for grant in s["grants"]:
        validate_item(grant)
        if s["engine"] == "codex":
            require(grant["capability"] in ("skills", "mcp_tools") and
                    set(grant["pins"]) == set(grant["scope"]), "Codex 来源未固定")
        else:
            require(grant["capability"] != "skills", "原生角色不可授予 Codex 技能")
        gid = identifier(grant["grantId"])
        require(gid not in seen and gid not in s["retired"] and grant["grantedBy"] == s["leadId"]
                and grant["taskKey"] == s["taskKey"] and isinstance(grant["grantedAt"], str)
                and not grant.get("revokedAt") and not grant.get("usedAt"), "授权记录无效或已失效")
        if grant["duration"] == "once":
            require(type(grant["remainingUses"]) is int and grant["remainingUses"] == 1, "一次授权已耗尽")
        seen.add(gid)
    return s


def store_path(home, agent_id):
    return home / "role-allowlist" / "runtime-grants" / (identifier(agent_id) + ".json")


@contextmanager
def locked(home, agent_id, create=False):
    path = store_path(home, agent_id)
    parent = path.parent.parent
    require(parent.resolve(strict=True) == parent and parent.stat().st_uid == os.getuid()
            and not parent.stat().st_mode & 0o022, "不可信的角色目录")
    private_dir(path.parent, create)
    lock_path = path.with_suffix(".lock")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "rb+") as stream:
        regular(lock_path)
        fcntl.flock(stream, fcntl.LOCK_EX)
        require(os.path.samestat(os.fstat(fd), lock_path.stat()), "锁文件被替换")
        if create and not os.path.lexists(path):
            state = {}
        else:
            state = validate_state(load_json(regular(path).read_bytes()), agent_id)
        old = json.dumps(state, sort_keys=True)
        yield state
        if json.dumps(state, sort_keys=True) != old:
            state["updatedAt"] = now()
            validate_state(state, agent_id)
            atomic(path, state)


def retire(s, grant, reason):
    s["grants"].remove(grant)
    record = dict(grant, endedBy=reason)
    if reason == "used":
        record.update(usedAt=now(), remainingUses=0)
    else:
        record.update(revokedAt=now())
    s["retired"][grant["grantId"]] = record


def add_grant(s, item, token, index, note="", request_id=None):
    gid = key("grant_", s["agentId"], token, index)
    if gid in s["retired"] or any(g["grantId"] == gid for g in s["grants"]):
        return
    row = dict(grantId=gid, requestId=request_id, taskKey=s["taskKey"], assignment=item["assignment"],
               grantedBy=s["leadId"], grantedAt=now(), note=note,
               **{k: item[k] for k in ("capability", "scope", "duration")})
    if "pins" in item:
        row["pins"] = item["pins"]
    if row["duration"] == "once":
        row["remainingUses"] = 1
    s["grants"].append(row)


def validate_request(s, item, home):
    validate_item(item, Path(s["cwd"]), protected_paths(home))
    if s["engine"] == "codex":
        from trusted_sources import resolve_pins
        pins = resolve_pins(home, item["capability"], item["scope"])
        if "pins" in item:
            require(all(pin == item["pins"].get(k) for k, pin in pins.items()), "申请后可信来源已变化")
        item["pins"] = pins
    else:
        require(item["capability"] != "skills", "原生角色不可授予 Codex 技能")
        if item["capability"] == "mcp_tools":
            for target in item["scope"]:
                tool = target.split(":", 1)[1]
                if tool != "*":
                    check_mcp(tool, {}, Path(s["cwd"]), protected_paths(home))
    return item


def settle(s, assignment):
    if not assignment or assignment not in s["assignments"]:
        return
    if any(r["assignment"] == assignment and
           (r["status"] == "pending" or r.get("delivered") and not r.get("answered"))
           for r in s["requests"].values()):
        return
    s["assignments"][assignment] = "completed"
    if "active" not in s["assignments"].values():
        for g in list(s["grants"]):
            if g["duration"] == "task":
                retire(s, g, "completed")


def process(home, s, op, args):
    check_binding(s, args)
    if op == "inspect":
        return
    if op == "close":
        for g in list(s["grants"]):
            retire(s, g, "closed")
        for r in s["requests"].values():
            if r["status"] == "pending":
                r.update(status="denied", decidedAt=now(), note="Session closed" if s.get("language") == "en" else "会话已关闭")
        s.update(closed=True, assignments={})
        return
    require(not s["closed"], "会话已关闭")
    if op == "revoke":
        target = identifier(args["grantId"])
        for g in list(s["grants"]):
            if g["grantId"] == target:
                retire(s, g, "manual")
                return
        require(target in s["retired"], "未找到有效的授权")
        return
    if op == "decide":
        r = s["requests"][identifier(args["requestId"])]
        require(r["status"] == "pending", "申请已处理")
        check_binding(s, r)
        require(s["assignments"].get(r["assignment"]) == "active", "任务已结束")
        decision = args["decision"]
        require(decision in ("approve", "deny"), "不支持的审批结果")
        note = args.get("note", "")
        require(isinstance(note, str) and len(note) <= 400, "备注过长")
        if decision == "approve":
            item = dict(r, scope=args.get("scope", r["scope"]), duration=args.get("duration", r["duration"]))
            validate_request(s, item, home)
            require(DURATIONS.index(item["duration"]) <= DURATIONS.index(r["duration"]) and
                    narrow(r["capability"], r["scope"], item["scope"]), "审批不能扩大申请范围或延长有效期")
            add_grant(s, item, r["requestId"], 0, note, r["requestId"])
            r.update(approvedScope=item["scope"], approvedDuration=item["duration"])
        r.update(status="approved" if decision == "approve" else "denied", note=note,
                 decidedAt=now(), decisionTurn=args["turnId"])
        return
    if op == "ack":
        r = s["requests"][identifier(args["requestId"])]
        if r["status"] == args["status"]:
            r["notified" if r["status"] == "pending" else "delivered"] = True
        return
    assignment = safe_string(args.get("assignment"), 200)
    if op in ("request", "finish"):
        for rid in args.get("responses", []):
            request = s["requests"][identifier(rid)]
            require(request["status"] != "pending" and request["assignment"] == assignment, "审批回执不匹配")
            request["answered"] = True
    if op == "dispatch":
        items = args["items"]
        require(isinstance(items, list) and len(items) <= 3, "派工最多预授予三项能力")
        if assignment in s["assignments"]:
            return
        s["assignments"][assignment] = "active"
        for i, item in enumerate(items):
            validate_request(s, item, home)
            add_grant(s, dict(item, assignment=assignment), assignment, i, item.get("reason", "派工预分配"))
    elif op == "abort":
        for g in list(s["grants"]):
            if g.get("assignment") == assignment:
                retire(s, g, "dispatch-error")
        s["assignments"].pop(assignment, None)
    elif op == "finish":
        # Only the server marks a terminal turn without a client message ID.
        # Do not attribute a second queued answer or a replay to this turn.
        if args.get("unattributed") and not args.get("responses"):
            waiting = [r for r in s["requests"].values() if r["assignment"] == assignment
                       and r.get("delivered") and not r.get("answered")]
            if len(waiting) == 1 and args.get("turnId") and waiting[0]["turnId"] != args["turnId"]:
                waiting[0]["answered"] = True
        settle(s, assignment)
    elif op == "request":
        items = args["items"]
        require(isinstance(items, list) and 1 <= len(items) <= 3, "每次可申请一至三项能力")
        require(assignment in s["assignments"], "申请未绑定已派发的任务")
        for i, item in enumerate(items):
            validate_request(s, item, home)
            reason = safe_string(item["reason"], 800)
            req = key("capreq_", s["agentId"], args["turnId"], i)
            if req in s["requests"] or any(r["status"] == "pending" and
                    all(r[k] == item[k] for k in ("capability", "scope", "duration"))
                    for r in s["requests"].values()):
                continue
            # A human can ask for a follow-up in the already dispatched member
            # thread. This does not reinstate any earlier task grants.
            s["assignments"][assignment] = "active"
            s["requests"][req] = {**{k:s[k] for k in BINDING}, "assignment":assignment, "requestId":req,
                "turnId":args["turnId"], "reason":reason, "status":"pending", "requestedAt":now(),
                **{k:item[k] for k in ("capability", "scope", "duration", "pins") if k in item}}
    else:
        raise Denied("未知的授权操作")


def mutate(home, args):
    op = args["op"]
    if op == "validate":
        cwd = Path(args["cwd"]).resolve(strict=True)
        for item in args["items"]:
            validate_request({"cwd":str(cwd), "engine":args["engine"]}, item, home)
        return {}
    agent_id = identifier(args["agentId"])
    if op == "close" and not os.path.lexists(store_path(home, agent_id)):
        return {}
    with locked(home, agent_id, create=op == "open") as s:
        if op == "open":
            engine = args.get("engine", "antigravity")
            provider = args.get("provider", engine)
            guard = policy_for(home, args["roleId"], engine, provider)
            if not s:
                s.update({k:args[k] for k in BINDING}, version=1, baseGuardrail=guard, updatedAt=now(),
                         grants=[], retired={}, requests={}, assignments={}, closed=False,
                         engine=engine, provider=provider, enforcement=LEVELS[engine])
            else:
                check_binding(s, args)
                if s["closed"] or s["baseGuardrail"] != guard:
                    process(home, s, "close", args)
                    s.update(closed=False, baseGuardrail=guard)
            s["language"] = "en" if args.get("language") == "en" else "zh-CN"
        elif op == "permission":
            check_binding(s, args)
            require(not s["closed"] and s["enforcement"] == "permission-gate", "授权会话无效")
            from native_tools import native_tool
            from antigravity_hook import evaluate
            request = args["request"]
            require(request.get("provider", s["engine"]) == s["engine"] and request.get("kind") == "tool",
                    "权限事件来源不匹配")
            event = key("event_", request["id"])
            seen = s.setdefault("permissionReceipts", {})
            require(event not in seen, "权限请求已经处理")
            tool = native_tool(request["name"], request.get("input") or {}, request.get("detail"))
            result = evaluate(tool, s, home)
            seen[event] = now()
            if len(seen) > 512:
                del seen[next(iter(seen))]
            return result
        else:
            process(home, s, op, args)
    return s


if __name__ == "__main__":
    try:
        os.umask(0o077)
        result = mutate(Path(sys.argv[1]).resolve(strict=True), load_json(sys.stdin.buffer.read(MAX_BYTES)))
        print(json.dumps({"state":result}, ensure_ascii=False))
    except Denied as exc:
        print(json.dumps({"error":str(exc)[:400]}, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"error":"授权数据缺失、损坏或不可信，操作已拒绝 (" + type(exc).__name__ + ")"}))
