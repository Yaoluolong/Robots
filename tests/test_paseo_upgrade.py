"""Exercise the actual launcher after a bundled Paseo skill changes on upgrade."""
import copy
import fcntl
import hashlib
import json
import os
import plistlib
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'launcher'))
from policy import Denied, Policy


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def archive(path, files):
    tree = {'files': {}}
    contents = b''
    for name, data in files.items():
        branch = tree
        parts = name.split('/')
        for part in parts[:-1]:
            branch = branch['files'].setdefault(part, {'files': {}})
        branch['files'][parts[-1]] = {'offset': str(len(contents)), 'size': len(data)}
        contents += data
    header = json.dumps(tree).encode()
    padded = header + b'\0' * (-len(header) % 4)
    path.write_bytes(struct.pack('<4I', 4, len(padded) + 8, len(padded) + 4, len(header)) + padded + contents)


class PaseoUpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.directory = self.home / '.paseo/role-allowlist'
        self.directory.mkdir(parents=True, mode=0o700)
        self.skill = self.home / '.agents/skills/paseo/SKILL.md'
        self.skill.parent.mkdir(parents=True)
        self.original = b'---\nname: paseo\n---\nOriginal instructions\n'
        self.skill.write_bytes(self.original)
        self.app = self.home / 'Paseo.app'
        (self.app / 'Contents/Resources').mkdir(parents=True)
        (self.app / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'sh.paseo.desktop'}))
        self.asar = self.app / 'Contents/Resources/app.asar'
        self.vendor_path = 'node_modules/@getpaseo/server/dist/server/skills/paseo/SKILL.md'
        archive(self.asar, {self.vendor_path: self.original})
        self.codex = self.home / 'codex'
        self.codex.write_text('#!/bin/sh\necho codex-cli 0.173.0\n')
        self.codex.chmod(0o700)
        self.ref = {'path': str(self.skill), 'sha256': hashlib.sha256(self.original).hexdigest()}
        self.policy = {'version': 1, 'codex': str(self.codex), 'roles': {
            'a': {'profile': 'A', 'skills': [self.ref.copy()], 'mcp': {}},
            'b': {'profile': 'B', 'skills': [self.ref.copy()], 'mcp': {}},
            'empty': {'profile': 'EMPTY', 'skills': [], 'mcp': {}},
        }}
        self.policy_file = self.directory / 'policy.json'
        self.policy_file.write_bytes(encoded(self.policy)); self.policy_file.chmod(0o600)
        self.sources = self.directory / 'sources.json'
        self.sources.write_bytes(encoded([{'kind': 'skill', 'name': '', 'ref': self.ref.copy()}]))
        self.sources.chmod(0o600)
        self.trust = self.directory / 'paseo-skills.json'
        self.trust.write_bytes(encoded({'version': 1, 'app': str(self.app),
                                        'skillsRoot': str(self.home / '.agents/skills')}))
        self.trust.chmod(0o600)

    def upgrade(self, suffix='Next version'):
        data = b'---\nname: paseo\n---\n' + suffix.encode() + b'\n'
        self.skill.write_bytes(data)
        archive(self.asar, {self.vendor_path: data})
        return data

    def launch(self, provider='a', timeout=10):
        return subprocess.run([sys.executable, str(ROOT / 'launcher/main.py'), str(self.policy_file),
                               provider, '--version'], capture_output=True, text=True,
                              env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}, timeout=timeout)

    def test_open_policy_survives_a_trusted_official_upgrade_without_reopen(self):
        current = Policy(self.policy_file, 'a')
        self.upgrade()
        current.verify()
        self.assertEqual(current.skills[self.skill]['sha256'], hashlib.sha256(self.skill.read_bytes()).hexdigest())
        self.upgrade('Another update')
        current.verify()

    def test_open_policy_does_not_accept_a_forged_official_pin_or_grant_change(self):
        current = Policy(self.policy_file, 'a')
        self.upgrade()
        self.skill.write_bytes(b'not from the trusted app')
        self.policy['roles']['a']['skills'][0]['sha256'] = hashlib.sha256(self.skill.read_bytes()).hexdigest()
        self.policy_file.write_bytes(encoded(self.policy))
        with self.assertRaises(Denied):
            current.verify()

    def test_valid_official_update_cannot_hide_a_changed_role_binding(self):
        current = Policy(self.policy_file, 'a')
        self.upgrade()
        self.policy['roles']['a']['profile'] = 'DIFFERENT'
        self.policy_file.write_bytes(encoded(self.policy))
        with self.assertRaisesRegex(Denied, 'role policy changed'):
            current.verify()

    def test_launcher_survives_two_upgrades_and_syncs_existing_grants_only(self):
        for version in ('0.19.2', '0.20.0'):
            data = self.upgrade(version)
            result = self.launch()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('codex-cli 0.173.0', result.stdout)
            policy = json.loads(self.policy_file.read_bytes())
            expected = copy.deepcopy(self.policy)
            for name in ('a', 'b'):
                expected['roles'][name]['skills'][0]['sha256'] = hashlib.sha256(data).hexdigest()
            self.assertEqual(policy, expected)
            self.assertEqual(json.loads(self.sources.read_bytes())[0]['ref'], policy['roles']['a']['skills'][0])
            Policy(self.policy_file, 'b').verify()
        backups = list(self.directory.glob('backup-paseo-skills-*'))
        self.assertEqual(len(backups), 2)
        self.assertTrue(any((b / 'policy.json').read_bytes() == encoded(self.policy) for b in backups))
        before = self.policy_file.stat().st_mtime_ns
        self.assertEqual(self.launch().returncode, 0)
        self.assertEqual(self.policy_file.stat().st_mtime_ns, before)

    def test_modified_local_skill_still_fails_closed_without_any_writes(self):
        self.upgrade()
        self.skill.write_bytes(b'Unauthorized instructions')
        originals = [p.read_bytes() for p in (self.policy_file, self.sources)]
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('source digest mismatch', result.stderr)
        self.assertEqual(originals, [p.read_bytes() for p in (self.policy_file, self.sources)])
        self.assertEqual(self.launch('empty').returncode, 0)

    def test_missing_bundle_and_absent_opt_in_keep_original_digest_check(self):
        self.upgrade(); self.asar.unlink()
        self.assertIn('source digest mismatch', self.launch().stderr)
        archive(self.asar, {self.vendor_path: self.skill.read_bytes()})
        self.trust.unlink()
        self.assertIn('source digest mismatch', self.launch().stderr)

    def test_same_named_third_party_skill_is_never_refreshed(self):
        other = self.home / 'third-party/paseo/SKILL.md'
        other.parent.mkdir(parents=True); other.write_bytes(self.original)
        self.policy['roles']['a']['skills'][0]['path'] = str(other)
        self.policy_file.write_bytes(encoded(self.policy))
        data = self.upgrade(); other.write_bytes(data)
        self.assertIn('source digest mismatch', self.launch().stderr)
        self.assertEqual(json.loads(self.policy_file.read_bytes())['roles']['a'], self.policy['roles']['a'])

    def test_bundle_link_and_invalid_archive_do_not_authorize_changed_skill(self):
        self.upgrade(); self.asar.write_bytes(b'not an asar archive')
        self.assertIn('source digest mismatch', self.launch().stderr)
        archive(self.asar, {self.vendor_path: self.skill.read_bytes()})
        actual = self.home / 'elsewhere.asar'; self.asar.rename(actual); self.asar.symlink_to(actual)
        self.assertIn('source digest mismatch', self.launch().stderr)

    def test_mcp_and_ungranted_vendor_skills_do_not_gain_new_authorization(self):
        source = self.home / 'mcp.json'
        source.write_bytes(encoded({'docs': {'url': 'https://example.org/mcp'}}))
        mcp = {'source': str(source), 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
        self.policy['roles']['a']['mcp']['docs'] = mcp.copy()
        self.policy_file.write_bytes(encoded(self.policy))
        self.upgrade()
        source.write_bytes(encoded({'docs': {'url': 'https://changed.example.org/mcp'}}))
        result = self.launch()
        self.assertIn('source digest mismatch: ' + str(source), result.stderr)
        current = json.loads(self.policy_file.read_bytes())
        self.assertEqual(current['roles']['a']['mcp']['docs'], mcp)
        self.assertEqual(current['roles']['empty']['skills'], [])

    def test_untrusted_opt_in_permissions_are_rejected(self):
        self.upgrade(); self.trust.chmod(0o666)
        before = self.policy_file.read_bytes()
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('untrusted Paseo refresh source', result.stderr)
        self.assertEqual(before, self.policy_file.read_bytes())

    def test_symlinked_local_skill_cannot_be_refreshed(self):
        self.upgrade()
        real = self.home / 'replacement.md'
        self.skill.rename(real); self.skill.symlink_to(real)
        before = self.policy_file.read_bytes()
        self.assertIn('source is not a canonical regular file', self.launch().stderr)
        self.assertEqual(before, self.policy_file.read_bytes())

    def test_concurrent_launches_preserve_valid_policy_and_catalog(self):
        self.upgrade()
        command = [sys.executable, str(ROOT / 'launcher/main.py'), str(self.policy_file), 'a', '--version']
        processes = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
        results = [(*process.communicate(timeout=15), process.returncode) for process in processes]
        for stdout, stderr, code in results:
            self.assertEqual(code, 0, stderr.decode())
        Policy(self.policy_file, 'a').verify()
        self.assertEqual(len(list(self.directory.glob('backup-paseo-skills-*'))), 1)

    def test_unchanged_startup_does_not_wait_for_editor_reload_lock(self):
        with (self.directory / '.install.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.launch(timeout=2)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_editor_refreshes_before_computing_revision(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        from editor import Editor
        home = self.directory.parent
        (home / 'config.json').write_bytes(encoded({'agents': {'providers': {}}, 'daemon': {'agentProfiles': []}}))
        self.upgrade()
        result = subprocess.run([sys.executable, '-I', str(ROOT / 'tools/editor.py'), str(home)],
                                input='{"action":"read"}', capture_output=True, text=True, timeout=15)
        response = json.loads(result.stdout)
        self.assertIn('state', response, response)
        Policy(self.policy_file, 'a').verify()
        options = [o for o in response['state']['options'] if o['path'] == str(self.skill)]
        self.assertEqual(len(options), 1)
        self.assertIsNone(options[0]['error'])

    def test_pending_editor_transaction_fails_fast_before_refresh_lock(self):
        self.upgrade()
        before = self.policy_file.read_bytes()
        (self.directory / '.profile-transaction').write_bytes(b'[]')
        with (self.directory / '.install.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.launch(timeout=2)
        self.assertIn('pending role edit', result.stderr)
        self.assertEqual(self.policy_file.read_bytes(), before)

    def test_team_preflight_can_refresh_trusted_paseo_skills_before_reporting_health(self):
        self.upgrade()
        (self.directory.parent / 'config.json').write_bytes(encoded({
            'daemon': {'agentProfiles': []}, 'agents': {'providers': {}}}))
        result = subprocess.run([sys.executable, str(ROOT / 'tools/health.py'), str(self.directory.parent),
                                 '--roles-only', '--refresh-paseo-skills'], capture_output=True, text=True, timeout=10)
        self.assertIn('roles', json.loads(result.stdout))
        Policy(self.policy_file, 'a').verify()


if __name__ == '__main__':
    unittest.main()
