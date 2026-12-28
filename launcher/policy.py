"""Read pinned local grants without incorporating ambient grants by name."""
import hashlib
import json
import os
import re
import stat
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


class Denied(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Denied(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate key in configuration")
        result[key] = value
    return result


def load_json(data):
    return json.loads(data, object_pairs_hook=unique)


def plugin_cache_root(path, cache=None):
    path = Path(path)
    roots = [Path(cache or Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex') / 'plugins/cache').resolve()]
    # Also recognize references imported from another host's default Codex home.
    for index in range(len(path.parts) - 2):
        if path.parts[index:index + 3] == ('.codex', 'plugins', 'cache'):
            roots.append(Path(*path.parts[:index + 3]))
    for root in roots:
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        if len(relative.parts) >= 4:
            return root / Path(*relative.parts[:3])
    return None


def snapshot_root(path):
    path = Path(path)
    for index in range(len(path.parts) - 5):
        if path.parts[index:index + 2] == ('vendor', 'plugin-skills'):
            root = Path(*path.parts[:index + 5])
            require(re.fullmatch(r'[a-f0-9]{64}', root.name), f'invalid skill snapshot path: {path}')
            return root
    return None


def verify_snapshot(root):
    """Verify the whole approved package, including relative documents and scripts."""
    def info(path):
        item = path.lstat()
        require(not stat.S_ISLNK(item.st_mode) and item.st_uid == os.getuid()
                and not item.st_mode & 0o222, f'skill snapshot must be owner-controlled and read-only: {path}')
        return item
    try:
        require(root.resolve(strict=True) == root and stat.S_ISDIR(info(root).st_mode), 'invalid skill snapshot root')
        manifest_path = root / '.snapshot.json'
        require(stat.S_ISREG(info(manifest_path).st_mode) and manifest_path.stat().st_size <= 4 * 1024 * 1024,
                'invalid skill snapshot manifest')
        record = load_json(manifest_path.read_bytes())
        require(isinstance(record, dict) and record.get('version') == 1, 'invalid skill snapshot version')
        files = record.get('files')
        require(isinstance(files, dict) and len(files) <= 10000, 'invalid skill snapshot files')
        digest = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        require(digest == root.name == record.get('treeSha256'), 'skill snapshot manifest digest mismatch')
        for name, entry in files.items():
            relative = Path(name)
            require(not relative.is_absolute() and '..' not in relative.parts and relative.as_posix() == name
                    and name not in {'.', '.snapshot.json'} and isinstance(entry, dict)
                    and set(entry) == {'sha256', 'executable'} and isinstance(entry['sha256'], str)
                    and re.fullmatch(r'[a-f0-9]{64}', entry['sha256']) and type(entry['executable']) is bool,
                    'invalid skill snapshot entry')
        seen, pending, total, count = set(), [root], 0, 0
        while pending:
            directory = pending.pop()
            for path in directory.iterdir():
                count += 1
                require(count <= 20000, 'skill snapshot exceeds entry limit')
                item = info(path)
                if stat.S_ISDIR(item.st_mode):
                    pending.append(path)
                    continue
                require(stat.S_ISREG(item.st_mode), f'skill snapshot contains special file: {path}')
                name = path.relative_to(root).as_posix()
                if name == '.snapshot.json':
                    continue
                require(name in files, f'skill snapshot contains unapproved file: {path}')
                total += item.st_size
                require(total <= 64 * 1024 * 1024, 'skill snapshot exceeds size limit')
                entry = files[name]
                require(hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256']
                        and bool(item.st_mode & 0o111) == entry['executable'], f'skill snapshot file changed: {path}')
                seen.add(name)
        require(seen == files.keys(), 'skill snapshot files missing')
    except (OSError, ValueError, TypeError) as error:
        raise Denied(f'cannot validate skill snapshot: {root} ({type(error).__name__})') from None


def checked_skill(ref, snapshots=None):
    path, data = checked_file(ref, 'path')
    require(plugin_cache_root(path) is None, f'mutable plugin cache source; use a fixed skill snapshot: {path}')
    root = snapshot_root(path)
    if root is not None and (snapshots is None or root not in snapshots):
        verify_snapshot(root)
        if snapshots is not None:
            snapshots.add(root)
    return path, data


def checked_file(record, key, server=None):
    scoped = server is not None and record.get("scope") == "definition"
    fields = {key, "sha256", "scope"} if scoped else {key, "sha256"}
    require(isinstance(record, dict) and set(record) == fields, "invalid source reference")
    require(isinstance(record[key], str) and isinstance(record["sha256"], str)
            and re.fullmatch(r"[a-f0-9]{64}", record["sha256"]), "invalid path or sha256 in source reference")
    path = Path(record[key])
    try:
        require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file(),
                f"source is not a canonical regular file: {path}")
        data = path.read_bytes()
    except (RuntimeError, OSError) as exc:
        raise Denied(f"cannot read pinned source: {path} ({type(exc).__name__})") from None
    signed = definition_bytes(path, data, server) if scoped else data
    require(hashlib.sha256(signed).hexdigest() == record["sha256"], f"source digest mismatch: {path}")
    return path, data


def definition_bytes(path, data, name):
    require(path.suffix == ".toml", "definition pin requires native TOML")
    table = tomllib.loads(data.decode()).get("mcp_servers", {})
    require(name in table, f"MCP {name} missing from {path}")
    return json.dumps(table[name], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def strings(value):
    return isinstance(value, list) and all(isinstance(s, str) for s in value)


def server_definition(name, ref):
    require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "unsupported granted MCP identifier")
    source_ref = {key: value for key, value in ref.items() if key not in {"tools", "limit"}}
    path, data = checked_file(source_ref, "source", name)
    if path.suffix == ".toml":
        table = tomllib.loads(data.decode()).get("mcp_servers", {})
    else:
        document = load_json(data)
        table = document.get("mcpServers", document)
    require(name in table, f"MCP {name} missing from {path}")
    conf = table[name].copy()
    transport = conf.pop("type", None)
    fields = {"command", "args", "env_vars", "cwd", "url", "bearer_token_env_var",
              "env_http_headers", "enabled_tools", "enabled"}
    if source_ref.get("scope") == "definition":
        fields |= {"env", "startup_timeout_sec"}
        require(isinstance(conf.get("env", {}), dict) and
                all(isinstance(v, str) for v in conf.get("env", {}).values()), "invalid native MCP environment")
    require(set(conf) <= fields and conf.get("enabled", True) is True, f"unsupported MCP fields: {path} / {name}")
    if "command" in conf:
        require(transport in (None, "stdio") and Path(conf["command"]).is_absolute()
                and os.access(conf["command"], os.X_OK) and "url" not in conf
                and not ({"bearer_token_env_var", "env_http_headers"} & conf.keys()), f"invalid stdio MCP: {name}")
        require("cwd" not in conf or Path(conf["cwd"]).is_absolute(), f"relative MCP cwd: {name}")
        # Pin the default working directory for interpreters with relative script arguments.
        conf.setdefault("cwd", str(path.parent))
    else:
        url = urlsplit(conf.get("url", ""))
        require(transport in (None, "http", "streamable-http") and url.scheme == "https"
                and url.hostname and not (url.username or url.password or url.query or url.fragment)
                and not ({"cwd", "args", "env_vars"} & conf.keys()), f"invalid HTTPS MCP: {name}")
    for field in ("args", "env_vars", "enabled_tools"):
        require(field not in conf or strings(conf[field]), f"invalid {field}: {name}")
    require("enabled_tools" not in conf or conf["enabled_tools"], f"empty enabled_tools; remove server {name}")
    names = conf.get("env_vars", []) + list(conf.get("env_http_headers", {}).values())
    if "bearer_token_env_var" in conf:
        names.append(conf["bearer_token_env_var"])
    require(all(isinstance(key, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key)
                for key in names), f"invalid environment reference: {name}")
    if "limit" in ref:
        limit = ref["limit"]
        ceiling = conf.get("enabled_tools")
        require(strings(limit) and limit and len(limit) == len(set(limit))
                and all(t and (ceiling is None or t in ceiling) for t in limit), f"invalid source tool limit: {name}")
        conf["enabled_tools"] = limit
    if "tools" in ref:
        selected = ref["tools"]
        ceiling = conf.get("enabled_tools")
        require(strings(selected) and selected and len(selected) == len(set(selected))
                and all(tool and (ceiling is None or tool in ceiling) for tool in selected),
                f"invalid role tool selection: {name}")
        conf["enabled_tools"] = selected
    return path, conf


class Policy:
    def __init__(self, file, provider):
        self.file = Path(file)
        require(self.file.is_absolute() and self.file.resolve(strict=True) == self.file, "noncanonical policy path")
        stat = self.file.stat()
        require(stat.st_uid == os.getuid() and not stat.st_mode & 0o022, "policy must be owner-controlled")
        self.provider = provider
        self.raw = self.file.read_bytes()
        policy = load_json(self.raw)
        require(set(policy) == {"version", "codex", "roles"} and policy["version"] == 1, "unsupported policy schema")
        require(provider in policy["roles"], f"unknown managed provider: {provider}")
        self.codex = policy["codex"]
        require(Path(self.codex).is_absolute() and os.access(self.codex, os.X_OK), "invalid Codex executable")
        role = policy["roles"][provider]
        require({"profile", "skills", "mcp"} <= set(role) <= {"profile", "skills", "mcp", "playwrightModule", "category", "archived"}
                and isinstance(role.get("archived", False), bool) and isinstance(role["profile"], str)
                and isinstance(role["skills"], list) and isinstance(role["mcp"], dict), "invalid role configuration")
        require(sum(r["profile"] == role["profile"] for r in policy["roles"].values()) == 1, "duplicate profile binding")
        if "playwrightModule" in role:
            module = Path(role["playwrightModule"])
            require(module.is_absolute() and module.is_dir(), "invalid Playwright module directory")
        self.skills = {}
        snapshots = set()
        for ref in role["skills"]:
            path, _ = checked_skill(ref, snapshots)
            require(path.name == "SKILL.md" and path not in self.skills, f"invalid or duplicate skill: {path}")
            self.skills[path] = ref
        self.servers = {name: server_definition(name, ref) for name, ref in role["mcp"].items()}
        self.role = role

    def capabilities(self):
        # Archiving and recategorizing only change team routing. Existing sessions
        # still use their original provider and must pass the same grant checks.
        # Native grants belong to this provider, not the entire multi-role file.
        role = {key: value for key, value in self.role.items() if key not in {"category", "archived", "skills", "mcp"}}
        role["skills"] = {str(path): ref for path, ref in self.skills.items()}
        role["mcp"] = {
            name: {key: sorted(value) if key in {"tools", "limit"} else value for key, value in ref.items()}
            for name, ref in self.role["mcp"].items()
        }
        return {"codex": self.codex, "role": role}

    def verify(self, *, refresh_official=True):
        # The app trust already authorizes these updates. Revalidate on the next
        # request so an open session does not retain an obsolete official pin.
        from paseo_skills import SKILLS, refresh, trusted_pins
        if refresh_official and self.file.name == 'policy.json' and any(path.parent.name in SKILLS for path in self.skills):
            refresh(self.file.parent)
        if self.file.read_bytes() != self.raw:
            current = Policy(self.file, self.provider)
            expected = self.capabilities()
            if current.capabilities() != expected:
                changed = [ref for path, ref in current.skills.items()
                           if path in self.skills and ref != self.skills[path]]
                require(trusted_pins(self.file.parent, changed), "role policy changed; reopen this Paseo session")
                for ref in changed:
                    expected['role']['skills'][ref['path']] = ref
                require(current.capabilities() == expected, "role policy changed; reopen this Paseo session")
            require(self.file.read_bytes() == current.raw, "policy changed during validation; retry")
            self.__dict__.update(current.__dict__)
        snapshots = set()
        for ref in self.skills.values():
            checked_skill(ref, snapshots)
        for name, ref in self.role["mcp"].items():
            checked_file({k: v for k, v in ref.items() if k not in {"tools", "limit"}}, "source", name)


    def runtime_view(self, *, skills=None, server=None):
        """Overlay verified pins without ever broadening the long-lived MCP process."""
        return ScopedPolicy(self, skills or {}, server)


class ScopedPolicy:
    def __init__(self, base, skills, server):
        self.base, self.codex, self.file = base, base.codex, base.file
        self.provider = base.provider
        self.extras = skills
        if server is None:
            self.role, self.servers = base.role, base.servers
            self.skills = {**base.skills, **skills}
        else:
            name, ref = server
            require(not skills and len(ref.get("tools", [])) == 1, "expected a single delegated MCP tool")
            self.role = {"mcp": {name: ref}}
            self.servers = {name: server_definition(name, ref)}
            self.skills = {}

    def verify(self):
        self.base.verify()
        for path, ref in self.extras.items():
            require(checked_skill(ref)[0] == path, "delegated skill changed")
        if self.servers is not self.base.servers:
            for name, ref in self.role["mcp"].items():
                require(server_definition(name, ref) == self.servers[name], "delegated MCP changed")


def toml(value):
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, list):
        return "[" + ", ".join(map(toml, value)) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(toml(k) + "=" + toml(v) for k, v in value.items()) + "}"
    raise Denied("unsupported Codex override value")
