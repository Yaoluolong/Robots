import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'launcher'))
from policy import Denied, Policy, checked_file
from skill_snapshots import freeze_ref, migrate, publish, read_tree
from unittest.mock import patch
from configure import pin


class SkillSnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.directory = self.home / 'role-allowlist'
        self.directory.mkdir(mode=0o700)
        self.cache = self.home / 'cache'
        self.package = self.cache / 'maker/plugin/1.0'
        self.skill = self.package / 'skills/one/SKILL.md'
        self.skill.parent.mkdir(parents=True)
        self.skill.write_bytes(b'---\nname: one\n---\nUse ./details.md\n')
        (self.skill.parent / 'details.md').write_bytes(b'approved relative document')
        self.ref = {'path':str(self.skill),'sha256':hashlib.sha256(self.skill.read_bytes()).hexdigest()}
        self.policy = {'version':1, 'codex':sys.executable, 'roles':{
            'a':{'profile':'A','skills':[self.ref.copy()],'mcp':{}},
            'b':{'profile':'B','skills':[],'mcp':{}}}}
        self.file = self.directory / 'policy.json'
        self.file.write_text(json.dumps(self.policy)); self.file.chmod(0o600)
        self.sources = self.directory / 'sources.json'
        self.sources.write_text(json.dumps([{'kind':'skill','name':'','ref':self.ref.copy()}]));self.sources.chmod(0o600)

    def git(self, *args):
        return subprocess.check_output(['git','-C',str(self.package),*args], stderr=subprocess.DEVNULL).decode().strip()

    def test_cache_updates_cannot_change_the_granted_snapshot_or_relative_assets(self):
        frozen = freeze_ref(self.directory, self.ref, cache=self.cache)
        self.assertNotEqual(frozen['path'], self.ref['path'])
        self.assertEqual(frozen['sha256'], self.ref['sha256'])
        self.skill.write_bytes(b'upstream update')
        (self.skill.parent / 'details.md').write_bytes(b'changed dependency')
        checked_file(frozen, 'path')
        self.assertEqual((Path(frozen['path']).parent / 'details.md').read_bytes(), b'approved relative document')
        self.assertEqual(Path(frozen['path']).stat().st_mode & 0o222, 0)
        self.assertEqual(Path(frozen['path']).parent.stat().st_mode & 0o222, 0)

    def test_same_tree_reuses_a_snapshot_and_changed_tree_gets_a_new_one(self):
        first = freeze_ref(self.directory, self.ref, cache=self.cache)
        self.assertEqual(first, freeze_ref(self.directory, self.ref, cache=self.cache))
        (self.skill.parent / 'details.md').write_bytes(b'updated supporting document')
        second = freeze_ref(self.directory, self.ref, cache=self.cache)
        self.assertNotEqual(first['path'], second['path'])
        self.assertEqual(first['sha256'], second['sha256'])

    def test_modified_existing_snapshot_is_rejected(self):
        frozen = freeze_ref(self.directory, self.ref, cache=self.cache)
        target = Path(frozen['path']); target.chmod(0o600); target.write_bytes(b'tampered')
        with self.assertRaisesRegex(Denied, 'snapshot was modified'):
            freeze_ref(self.directory, self.ref, cache=self.cache)

    def test_drift_without_matching_history_is_not_silently_repinned(self):
        before = self.file.read_bytes()
        self.skill.write_bytes(b'changed without history')
        with self.assertRaisesRegex(Denied, 'no recoverable Git history'):
            migrate(self.home, cache=self.cache, apply=True)
        self.assertEqual(self.file.read_bytes(), before)

    def test_migration_recovers_old_approved_commit_and_preserves_all_grants(self):
        self.git('init');self.git('add','.')
        self.git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-m','approved')
        approved_commit = self.git('rev-parse','HEAD')
        self.skill.write_bytes(b'upstream replacement')
        self.git('add','.');self.git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-m','update')
        before = self.file.read_bytes()
        report = migrate(self.home, cache=self.cache, apply=False)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(report['uniqueSkills'], 1)
        report = migrate(self.home, cache=self.cache, apply=True)
        after = json.loads(self.file.read_bytes())
        ref = after['roles']['a']['skills'][0]
        self.assertEqual(ref['sha256'], self.ref['sha256'])
        self.assertEqual(Path(ref['path']).read_bytes(), b'---\nname: one\n---\nUse ./details.md\n')
        self.assertEqual(after['roles']['b'], self.policy['roles']['b'])
        self.assertEqual(after['roles']['a']['mcp'], {})
        self.assertEqual(json.loads(self.sources.read_bytes())[0]['ref'], ref)
        self.assertEqual((Path(report['backup'])/'policy.json').read_bytes(), before)
        Policy(self.file, 'a').verify()
        self.assertEqual(migrate(self.home, cache=self.cache, apply=True)['packages'], 0)

    def test_source_symlinks_are_not_followed_into_external_files(self):
        secret = self.home/'external';secret.write_bytes(b'private')
        (self.package/'leak').symlink_to(secret)
        with self.assertRaisesRegex(Denied, 'refuses symlink'):
            freeze_ref(self.directory, self.ref, cache=self.cache)

    def test_a_non_plugin_source_keeps_its_existing_path_and_pin(self):
        ref = {'path':str(self.home/'local/SKILL.md'),'sha256':'0'*64}
        self.assertEqual(freeze_ref(self.directory, ref, cache=self.cache), ref)

    def grant_frozen(self):
        frozen = freeze_ref(self.directory, self.ref, cache=self.cache)
        self.policy['roles']['a']['skills'] = [frozen]
        self.file.write_text(json.dumps(self.policy))
        return Policy(self.file, 'a'), Path(frozen['path'])

    def test_runtime_checks_supporting_files_even_when_skill_digest_is_unchanged(self):
        policy, skill = self.grant_frozen()
        details = skill.parent / 'details.md'
        details.chmod(0o600); details.write_bytes(b'altered'); details.chmod(0o400)
        with self.assertRaisesRegex(Denied, 'snapshot'):
            policy.verify()

    def test_runtime_rejects_extra_files_and_writable_snapshot_directories(self):
        policy, skill = self.grant_frozen()
        skill.parent.chmod(0o700)
        with self.assertRaisesRegex(Denied, 'snapshot'):
            policy.verify()
        extra = skill.parent / 'extra.md'; extra.write_bytes(b'unapproved'); extra.chmod(0o400)
        skill.parent.chmod(0o500)
        with self.assertRaisesRegex(Denied, 'snapshot'):
            policy.verify()

    def test_runtime_rejects_a_mutable_cache_grant_before_upstream_updates(self):
        with patch.dict(os.environ, {'CODEX_HOME':str(self.home)}):
            cache = self.home / 'plugins/cache'
            target = cache / 'maker/plugin/1.0/SKILL.md'
            target.parent.mkdir(parents=True); target.write_bytes(self.skill.read_bytes())
            self.policy['roles']['a']['skills'] = [{**self.ref, 'path':str(target)}]
            self.file.write_text(json.dumps(self.policy))
            with self.assertRaisesRegex(Denied, 'mutable plugin cache'):
                Policy(self.file, 'a')

    def test_installer_skill_pin_freezes_plugin_sources(self):
        with patch.dict(os.environ, {'CODEX_HOME':str(self.home)}):
            cache = self.home / 'plugins/cache'
            target = cache / 'maker/plugin/1.0/SKILL.md'
            target.parent.mkdir(parents=True); target.write_bytes(self.skill.read_bytes())
            frozen = pin(target, 'path', directory=self.directory)
            self.assertNotEqual(frozen['path'], str(target))
            target.write_bytes(b'upstream update')
            checked_file(frozen, 'path')

    def test_migration_under_install_lock_handles_missing_source_catalog(self):
        self.sources.unlink()
        migrate(self.home, cache=self.cache, apply=True, locked=True)
        Policy(self.file, 'a').verify()
        self.assertEqual(json.loads(self.sources.read_bytes()), [])


if __name__ == '__main__':
    unittest.main()
