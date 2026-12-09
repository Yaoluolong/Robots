"""Recoverable writes for a Robots profile and its matching launcher policy."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from configure import encode, replace
from policy import load_json, require


def sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def current(path):
    return path.read_bytes() if path.exists() else None


def finish(home):
    directory = home / "role-allowlist"
    journal = directory / ".profile-transaction"
    if not journal.exists():
        return
    targets = {"config": home / "config.json", "policy": directory / "policy.json",
               "commands": directory / "previous-commands.json"}
    for entry in load_json(journal.read_bytes()):
        dest = targets[entry["target"]]
        stage = dest.parent / entry["stage"]
        require(stage.parent == dest.parent and stage.name.startswith(".robots-profile-"), "invalid profile staging path")
        actual = sha(current(dest))
        if actual == entry["after"]:
            stage.unlink(missing_ok=True)
            continue
        require(actual == entry["before"] and sha(current(stage)) == entry["after"],
                f"concurrent host configuration change; inspect {dest} and {journal}")
        os.replace(stage, dest)
    # Only the daemon CLI can apply changes to active provider and profile registries.
    cli = shutil.which("paseo") or "/Applications/Paseo.app/Contents/Resources/bin/paseo"
    result = subprocess.run([cli, "--home", str(home), "reload", "--json"], capture_output=True, timeout=12)
    require(result.returncode == 0, "配置已写入；主机重载失败。恢复连接后重新载入 Robots 可重试")
    journal.unlink()


def commit(home, changes):
    directory = home / "role-allowlist"
    entries = []
    staged = []
    journal = directory / ".profile-transaction"
    try:
        for key, target, before, value in changes:
            data = encode(value)
            if before == data:
                continue
            require(current(target) == before, f"配置已变化，请重新载入：{target}")
            with tempfile.NamedTemporaryFile(prefix=".robots-profile-", dir=target.parent, delete=False) as stream:
                stage = Path(stream.name)
                staged.append(stage)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            entries.append({"target": key, "before": sha(before), "after": sha(data), "stage": stage.name})
        if entries:
            replace(journal, encode(entries))
            finish(home)
    finally:
        if not journal.exists():
            for path in staged:
                path.unlink(missing_ok=True)
