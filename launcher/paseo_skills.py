"""Refresh existing Paseo skill pins only against an explicitly trusted local app."""
import fcntl
import hashlib
import json
import os
import plistlib
import struct
import tempfile
from pathlib import Path

from policy import Denied, load_json, require

SKILLS = {'paseo', 'paseo-help', 'paseo-plugin', 'paseo-advisor', 'paseo-committee', 'paseo-handoff'}
VENDOR = 'node_modules/@getpaseo/server/dist/server/skills'
MAX_FILE = 8 * 1024 * 1024


def controlled(path, *, app=False):
    info = path.stat()
    require(path.is_absolute() and path.resolve(strict=True) == path
            and info.st_uid in ({0, os.getuid()} if app else {os.getuid()})
            and not info.st_mode & 0o022, f'untrusted Paseo refresh source: {path}')


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def replace(path, data, previous):
    fd, name = tempfile.mkstemp(prefix='.paseo-skills-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        require((path.read_bytes() if path.exists() else None) == previous, f'concurrent edit; retry: {path}')
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def bundled_skills(app):
    """Read bounded, inline ASAR entries; never follow archive links or unpacked files."""
    controlled(app, app=True)
    controlled(app / 'Contents', app=True)
    controlled(app / 'Contents/Resources', app=True)
    info = app / 'Contents/Info.plist'
    controlled(info, app=True)
    require(plistlib.loads(info.read_bytes()).get('CFBundleIdentifier') == 'sh.paseo.desktop',
            'trusted app is not Paseo Desktop')
    archive = app / 'Contents/Resources/app.asar'
    controlled(archive, app=True)
    with archive.open('rb') as stream:
        prefix = stream.read(16)
        require(len(prefix) == 16, 'invalid Paseo ASAR header')
        size_size, header_size, pickle_size, json_size = struct.unpack('<4I', prefix)
        require(size_size == 4 and 0 < json_size <= 16 * 1024 * 1024
                and pickle_size == header_size - 4 and json_size <= header_size - 8
                and header_size <= 16 * 1024 * 1024 + 12, 'invalid Paseo ASAR sizes')
        header = load_json(stream.read(json_size))
        base = 8 + header_size
        result = {}
        for name in SKILLS:
            item = header
            try:
                for part in f'{VENDOR}/{name}/SKILL.md'.split('/'):
                    item = item['files'][part]
            except KeyError:
                continue
            require(not item.get('link') and not item.get('unpacked'), 'unsupported Paseo skill archive entry')
            offset, size = int(item['offset']), item['size']
            require(isinstance(size, int) and 0 <= size <= MAX_FILE and offset >= 0
                    and base + offset + size <= os.fstat(stream.fileno()).st_size, 'invalid Paseo skill extent')
            stream.seek(base + offset)
            result[name] = stream.read(size)
        return result


def enable(directory, app, skills_root):
    """Explicit installation step: authorize updates from this locally installed app."""
    app = app.resolve(strict=True)
    skills_root = skills_root.resolve(strict=True)
    controlled(directory); controlled(skills_root)
    bundled_skills(app)
    path = directory / 'paseo-skills.json'
    if path.exists():
        controlled(path)
    previous = path.read_bytes() if path.exists() else None
    desired = encode({'version': 1, 'app': str(app), 'skillsRoot': str(skills_root)})
    if desired != previous:
        replace(path, desired, previous)


def trusted_pins(directory, refs):
    """Validate changed pins in an open session against the existing app trust."""
    trust_file = directory / 'paseo-skills.json'
    if not trust_file.exists():
        return False
    controlled(directory); controlled(trust_file)
    trust = load_json(trust_file.read_bytes())
    require(set(trust) == {'version', 'app', 'skillsRoot'} and trust['version'] == 1,
            'invalid Paseo skill refresh configuration')
    root = Path(trust['skillsRoot'])
    controlled(root)
    vendor = bundled_skills(Path(trust['app']))
    for ref in refs:
        path = Path(ref['path'])
        if path.parent.parent != root or path.name != 'SKILL.md' or path.parent.name not in SKILLS:
            return False
        controlled(path)
        data = path.read_bytes()
        if vendor.get(path.parent.name) != data or hashlib.sha256(data).hexdigest() != ref['sha256']:
            return False
    return bool(refs)


def refresh(directory, *, locked=False):
    """Call before loading a new policy. The caller may already hold .install.lock."""
    trust_file = directory / 'paseo-skills.json'
    if not trust_file.exists():
        return []
    controlled(directory); controlled(trust_file)
    trust = load_json(trust_file.read_bytes())
    require(set(trust) == {'version', 'app', 'skillsRoot'} and trust['version'] == 1,
            'invalid Paseo skill refresh configuration')
    skills_root = Path(trust['skillsRoot'])
    controlled(skills_root)
    policy_file, sources_file = directory / 'policy.json', directory / 'sources.json'
    controlled(policy_file)
    raw = policy_file.read_bytes()
    policy = load_json(raw)
    require(policy.get('version') == 1, 'unsupported policy schema for Paseo skill refresh')
    source_raw = None
    if sources_file.exists():
        controlled(sources_file)
        source_raw = sources_file.read_bytes()
    sources = load_json(source_raw) if source_raw is not None else []
    require(isinstance(sources, list), 'invalid role source catalog')
    refs = [ref for role in policy['roles'].values() for ref in role['skills']]
    refs += [entry['ref'] for entry in sources if entry.get('kind') == 'skill']
    changed = {}
    for ref in refs:
        path = Path(ref['path'])
        if set(ref) != {'path', 'sha256'} or path.name != 'SKILL.md' or path.parent.name not in SKILLS:
            continue
        if path.parent.parent != skills_root:
            continue
        try:
            controlled(path)
            require(path.stat().st_size <= MAX_FILE, 'Paseo skill is too large')
            data = path.read_bytes()
        except (Denied, OSError, RuntimeError, ValueError):
            continue
        checksum = hashlib.sha256(data).hexdigest()
        if checksum != ref['sha256']:
            changed[str(path)] = (data, checksum)
    if not changed:
        return []
    try:
        vendor = bundled_skills(Path(trust['app']))
    except (Denied, OSError, ValueError, KeyError, TypeError, struct.error, plistlib.InvalidFileException):
        # Leave old pins in place; the ordinary validator rejects an affected role.
        return []
    approved = {path: checksum for path, (data, checksum) in changed.items()
                if vendor.get(Path(path).parent.name) == data}
    if not approved:
        return []
    # Fail before waiting on the editor's lock, including probes during its recovery reload.
    require(not (directory / '.profile-transaction').exists(),
            'pending role edit; reopen Robots to recover before refreshing Paseo skills')
    # Provider probes can run inside an editor-triggered daemon reload while the editor
    # holds this lock. Only a real refresh needs it; recompute from disk after acquiring.
    if not locked:
        lock_path = directory / '.install.lock'
        if lock_path.exists():
            controlled(lock_path)
        with lock_path.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return refresh(directory, locked=True)
    # Recheck bytes after reading the bundle, before touching either configuration file.
    require(all(Path(path).read_bytes() == changed[path][0] for path in approved),
            'Paseo skill changed during refresh; retry after update completes')
    for ref in refs:
        if ref['path'] in approved:
            ref['sha256'] = approved[ref['path']]
    require(policy_file.read_bytes() == raw
            and (sources_file.read_bytes() if sources_file.exists() else None) == source_raw,
            'concurrent role edit; retry Paseo skill refresh')
    backup = Path(tempfile.mkdtemp(prefix='backup-paseo-skills-', dir=directory))
    for name, data in [('policy.json', raw), ('sources.json', source_raw)]:
        if data is not None:
            fd = os.open(backup / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
    # Catalog first, policy last: retrying after an interruption finishes the same refresh.
    if source_raw is not None and encode(sources) != source_raw:
        replace(sources_file, encode(sources), source_raw)
    if encode(policy) != raw:
        replace(policy_file, encode(policy), raw)
    return sorted(approved)
