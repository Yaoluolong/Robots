#!/usr/bin/env python3
"""Keep explicitly granted plugin skills independent of mutable plugin caches."""
import argparse
from contextlib import nullcontext
import fcntl
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'launcher'))
from policy import Denied, Policy, checked_file, load_json, require, plugin_cache_root, verify_snapshot
from paseo_skills import controlled, encode, replace

MAX_BYTES = 64 * 1024 * 1024
MAX_FILES = 10000
METADATA = {'.codex-marketplace-install.json', '.codex-remote-plugin-install.json'}


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def plugin_root(path, cache=None):
    return plugin_cache_root(path, cache)


def read_tree(root):
    controlled(root)
    entries = {}
    total = 0
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        if '.git' in relative.parts or str(relative) in METADATA:
            continue
        require(not path.is_symlink(), f'plugin snapshot refuses symlink: {path}')
        if path.is_dir():
            continue
        controlled(path)
        require(path.is_file(), f'plugin snapshot requires regular files: {path}')
        total += path.stat().st_size
        require(total <= MAX_BYTES and len(entries) < MAX_FILES, 'plugin snapshot exceeds size limit')
        entries[relative.as_posix()] = (path.read_bytes(), bool(path.stat().st_mode & 0o111))
    return entries


def git_tree(root, revision):
    archive = subprocess.run(['git', '-C', str(root), 'archive', '--format=tar', revision],
                             capture_output=True, check=True, timeout=20).stdout
    require(len(archive) <= MAX_BYTES + 8 * 1024 * 1024, 'plugin Git archive exceeds size limit')
    entries, links, total = {}, {}, 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:') as stream:
        for item in stream:
            path = PurePosixPath(item.name)
            require(not path.is_absolute() and '..' not in path.parts and str(path) not in entries,
                    'unsafe plugin Git archive path')
            if item.isdir():
                continue
            if item.issym():
                target = path.parent / item.linkname
                require(not target.is_absolute() and '..' not in target.parts, 'plugin archive link escapes package')
                links[str(path)] = str(target)
                continue
            require(item.isfile(), 'plugin Git archive contains a link or special file')
            total += item.size
            require(total <= MAX_BYTES and len(entries) < MAX_FILES, 'plugin snapshot exceeds size limit')
            entries[str(path)] = (stream.extractfile(item).read(), bool(item.mode & 0o111))
    # Materialize only links to regular files within the same verified archive.
    for _ in range(len(links) + 1):
        for path, target in list(links.items()):
            if target in entries:
                entries[path] = entries[target]
                del links[path]
    require(not links, 'plugin archive has unresolved links or directory links')
    require(len(entries) <= MAX_FILES and sum(len(data) for data, _ in entries.values()) <= MAX_BYTES,
            'materialized plugin snapshot exceeds size limit')
    return entries


def approved_tree(root, refs):
    """Recover the already approved bytes; never accept an upstream update by repinning."""
    expected = [(Path(ref['path']).relative_to(root).as_posix(), ref['sha256']) for ref in refs]
    def matches(tree):
        return all(path in tree and checksum(tree[path][0]) == sha for path, sha in expected)
    current = read_tree(root)
    if matches(current):
        return current, None
    require((root / '.git').is_dir(), f'changed plugin source has no recoverable Git history: {root}')
    commits = subprocess.run(['git', '-C', str(root), 'rev-list', '--max-count=100', 'HEAD'],
                             capture_output=True, text=True, check=True, timeout=10).stdout.splitlines()
    for revision in commits:
        found = True
        for path, sha in expected:
            blob = subprocess.run(['git', '-C', str(root), 'show', revision + ':' + path],
                                  capture_output=True, timeout=10)
            if blob.returncode or checksum(blob.stdout) != sha:
                found = False
                break
        if found:
            tree = git_tree(root, revision)
            require(matches(tree), 'approved plugin files missing from Git archive')
            return tree, revision
    raise Denied(f'cannot recover all approved plugin bytes; review source explicitly: {root}')


def publish(directory, root, tree, revision=None):
    require('.snapshot.json' not in tree, 'plugin uses the reserved snapshot manifest filename')
    manifest = {path: {'sha256':checksum(data), 'executable':executable}
                for path, (data, executable) in tree.items()}
    tree_digest = checksum(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode())
    parent = directory / 'vendor/plugin-skills' / root.parent.parent.name / root.parent.name
    parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    controlled(parent)
    target = parent / tree_digest
    if target.exists():
        controlled(target)
        controlled(target / '.snapshot.json')
        existing = load_json((target / '.snapshot.json').read_bytes())
        require(existing.get('files') == manifest and read_tree(target) == {**tree,
                '.snapshot.json': ((target / '.snapshot.json').read_bytes(), False)}, 'existing skill snapshot was modified')
        verify_snapshot(target)
        return target
    stage = Path(tempfile.mkdtemp(prefix='.snapshot-stage-', dir=parent))
    try:
        for path, (data, executable) in tree.items():
            dest = stage / path
            dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            dest.write_bytes(data)
            dest.chmod(0o500 if executable else 0o400)
        record = {'version':1, 'origin':str(root), 'revision':revision, 'treeSha256':tree_digest, 'files':manifest}
        (stage / '.snapshot.json').write_bytes(encode(record))
        (stage / '.snapshot.json').chmod(0o400)
        for path in sorted((p for p in stage.rglob('*') if p.is_dir()), reverse=True):
            path.chmod(0o500)
        stage.chmod(0o500)
        os.rename(stage, target)
    finally:
        if stage.exists():
            for path in stage.rglob('*'):
                if path.is_dir():
                    path.chmod(0o700)
            stage.chmod(0o700)
            shutil.rmtree(stage)
    return target


def freeze_ref(directory, ref, *, cache=None):
    root = plugin_root(ref['path'], cache)
    if root is None:
        return ref.copy()
    checked_file(ref, 'path')
    tree = read_tree(root)
    relative = Path(ref['path']).relative_to(root)
    require(checksum(tree[relative.as_posix()][0]) == ref['sha256'], 'plugin source changed during snapshot')
    target = publish(Path(directory), root, tree)
    frozen = {'path':str(target / relative), 'sha256':ref['sha256']}
    checked_file(frozen, 'path')
    return frozen


def migrate(home, *, cache=None, apply=False, locked=False):
    directory = Path(home) / 'role-allowlist'
    controlled(directory)
    lock_path = directory / '.install.lock'
    with (nullcontext() if locked else lock_path.open('rb' if lock_path.exists() else 'a')) as lock:
        if not locked:
            fcntl.flock(lock, fcntl.LOCK_EX)
        require(not (directory / '.profile-transaction').exists(), 'pending profile transaction; recover the editor first')
        for name in ['policy.json', 'sources.json']:
            if (directory / name).exists():
                controlled(directory / name)
        originals = {name:(directory / name).read_bytes() if (directory / name).exists() else None
                     for name in ['policy.json', 'sources.json']}
        policy = load_json(originals['policy.json']); sources = load_json(originals['sources.json'] or b'[]')
        refs = [ref for role in policy['roles'].values() for ref in role['skills']]
        refs += [entry['ref'] for entry in sources if entry['kind'] == 'skill']
        packages = {}
        for ref in refs:
            root = plugin_root(ref['path'], cache)
            if root is not None:
                packages.setdefault(root, []).append(ref)
        plans = []
        for root, items in packages.items():
            tree, revision = approved_tree(root, items)
            plans.append((root, items, tree, revision))
        report = {'packages':len(plans), 'uniqueSkills':len({r['path'] for _, items, _, _ in plans for r in items}),
                  'roles':[provider for provider, role in policy['roles'].items()
                           if any(plugin_root(ref['path'], cache) is not None for ref in role['skills'])]}
        if not apply or not plans:
            return report
        mapping = {}
        for root, items, tree, revision in plans:
            target = publish(directory, root, tree, revision)
            for ref in items:
                mapping[ref['path']] = {'path':str(target / Path(ref['path']).relative_to(root)), 'sha256':ref['sha256']}
        for ref in refs:
            if ref['path'] in mapping:
                ref.update(mapping[ref['path']])
        with tempfile.NamedTemporaryFile(dir=directory) as staged:
            staged.write(encode(policy)); staged.flush()
            for provider in policy['roles']:
                Policy(staged.name, provider).verify()
        backup = Path(tempfile.mkdtemp(prefix='backup-plugin-snapshots-', dir=directory))
        for name, data in originals.items():
            if data is None:
                continue
            fd = os.open(backup / name, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
        for name, value in [('sources.json', sources), ('policy.json', policy)]:
            replace(directory / name, encode(value), originals[name])
        report['backup'] = str(backup)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path, default=Path.home() / '.paseo')
    parser.add_argument('--apply', action='store_true', help='Publish verified snapshots and migrate existing references')
    args = parser.parse_args()
    try:
        print(json.dumps(migrate(args.home.resolve(strict=True), apply=args.apply), ensure_ascii=False))
    except (Denied, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, Denied) else 'Cannot create approved plugin snapshots; inspect local sources')


if __name__ == '__main__':
    main()
