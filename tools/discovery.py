"""Local candidate inventory. Discovery reads metadata and never starts an MCP."""
import hashlib
import os
import tomllib
from pathlib import Path

from policy import Denied, definition_bytes, load_json


def global_candidates():
    user = Path.home()
    codex = Path(os.environ.get("CODEX_HOME") or user / ".codex").resolve()
    entries, warnings = [], []

    def contents(path):
        if path.stat().st_size > 8 * 1024 * 1024 or not path.is_file():
            raise ValueError
        return path.read_bytes()

    def skills(folder, origin):
        if not folder.is_dir():
            return
        # Stop at each skill root: its examples can themselves contain SKILL.md.
        pending, visited = [folder], set()
        while pending:
            current = pending.pop()
            real = current.resolve(strict=True)
            if real in visited:
                continue
            visited.add(real)
            skill = current / "SKILL.md"
            if skill.is_file():
                path = skill.resolve(strict=True)
                entries.append(("skill", "", {"path": str(path), "sha256": hashlib.sha256(contents(path)).hexdigest()}, origin))
            else:
                pending.extend(child for child in current.iterdir()
                               if not child.name.startswith(".") and child.name != "node_modules" and child.is_dir()
                               and (not child.is_symlink() or current == folder))

    def scan(action, path, *args):
        try:
            action(path, *args)
        except (Denied, OSError, ValueError, TypeError, RuntimeError, AttributeError, KeyError):
            warnings.append(f"无法完整读取来源：{path}")

    def servers(path, origin):
        if not path.is_file():
            return
        path = path.resolve(strict=True)
        data = contents(path)
        native = path.suffix == ".toml"
        if native:
            table = tomllib.loads(data.decode()).get("mcp_servers", {})
        else:
            table = load_json(data)
            table = table.get("mcpServers", table)
        for name in table:
            if native:
                ref = {"source": str(path), "scope": "definition",
                       "sha256": hashlib.sha256(definition_bytes(path, data, name)).hexdigest()}
            else:
                ref = {"source": str(path), "sha256": hashlib.sha256(data).hexdigest()}
            entries.append(("mcp", name, ref, origin))

    config = codex / "config.toml"
    scan(servers, config, "Codex 全局")
    for root, origin in [(codex / "skills", "Codex 全局"), (codex / "skills/.system", "Codex 内置"),
                         (user / ".agents/skills", "用户全局"), (Path("/etc/codex/skills"), "系统全局")]:
        scan(skills, root, origin)

    def plugin(directory, enabled):
        name, market = directory.name, directory.parent.name
        if f"{name}@{market}" not in enabled and not (directory / ".codex-remote-plugin-install.json").is_file():
            return
        versions = [p for p in directory.iterdir() if p.is_dir() and not p.name.startswith(".")]
        latest = directory / "latest"
        roots = {p.resolve(strict=True) for p in versions}
        if not roots:
            return
        if latest.is_dir():
            root = latest.resolve(strict=True)
        elif len(roots) == 1:
            root = roots.pop()
        else:
            warnings.append(f"无法确定已安装版本：{name}@{market}")
            return
        if root.parent != directory.resolve(strict=True):
            raise ValueError
        manifest = root / ".codex-plugin/plugin.json"
        if not manifest.exists():
            manifest = root / ".claude-plugin/plugin.json"
        spec = load_json(contents(manifest))
        origin = f"{name}@{market}"
        for field, default, reader in [("skills", "./skills", skills), ("mcpServers", "./.mcp.json", servers)]:
            locations = spec.get(field, default)
            if isinstance(locations, str):
                locations = [locations]
            if not isinstance(locations, list):
                warnings.append(f"无法解析插件 {origin} 的 {field} 来源")
                continue
            for location in locations:
                candidate = (root / location).resolve()
                if not candidate.is_relative_to(root):
                    raise ValueError
                scan(reader, candidate, origin)

    def plugins(cache):
        if cache.is_dir():
            installed = tomllib.loads(contents(config).decode()).get("plugins", {}) if config.exists() else {}
            for directory in sorted(cache.glob("*/*")):
                if directory.is_dir():
                    scan(plugin, directory, installed)

    scan(plugins, codex / "plugins/cache")
    return entries, sorted(set(warnings))
