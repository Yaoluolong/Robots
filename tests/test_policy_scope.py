import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'launcher'))
from main import Bridge
from policy import Denied, Policy


class PolicyScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.file = self.directory / 'policy.json'
        self.skill = self.directory / 'SKILL.md'
        self.skill.write_bytes(b'approved')
        self.ref = {'path':str(self.skill),'sha256':hashlib.sha256(self.skill.read_bytes()).hexdigest()}
        self.document = {'version':1,'codex':sys.executable,'roles':{
            'lead':{'profile':'LEAD','skills':[self.ref.copy()],'mcp':{},'category':'Game'},
            'design':{'profile':'DESIGN','skills':[],'mcp':{},'category':'Game'},
        }}
        self.save()
        self.policy = Policy(self.file, 'lead')

    def save(self, *, compact=False):
        self.file.write_text(json.dumps(self.document, indent=None if compact else 2))
        self.file.chmod(0o600)

    def test_other_role_grants_do_not_invalidate_an_open_lead(self):
        self.document['roles']['design']['skills'].append(self.ref.copy())
        self.save()
        self.policy.verify()

    def test_formatting_and_category_do_not_change_native_capabilities(self):
        self.document['roles']['lead']['category'] = 'Renamed'
        self.save(compact=True)
        self.policy.verify()

    def test_archiving_keeps_grants_and_rejects_invalid_markers(self):
        self.document['roles']['lead']['archived'] = True
        self.save()
        self.policy.verify()
        self.document['roles']['lead']['archived'] = 'false'
        self.save()
        with self.assertRaisesRegex(Denied, 'invalid role configuration'):
            Policy(self.file, 'lead')

    def test_own_revocation_is_still_rejected(self):
        self.document['roles']['lead']['skills'] = []
        self.save()
        with self.assertRaisesRegex(Denied, 'policy changed'):
            self.policy.verify()

    def test_own_tool_ceiling_and_profile_binding_are_still_rejected(self):
        for change in [{'profile':'OTHER'},{'playwrightModule':str(self.directory)}]:
            self.document['roles']['lead'].update(change); self.save()
            with self.assertRaisesRegex(Denied, 'policy changed'):
                self.policy.verify()

    def test_codex_binary_and_duplicate_profile_binding_are_rejected(self):
        self.document['codex'] = '/usr/bin/true'; self.save()
        with self.assertRaisesRegex(Denied, 'policy changed'):
            self.policy.verify()
        self.document['codex'] = sys.executable
        self.document['roles']['design']['profile'] = 'LEAD'; self.save()
        with self.assertRaisesRegex(Denied, 'duplicate profile'):
            self.policy.verify()

    def test_source_tampering_remains_rejected_after_an_unrelated_policy_edit(self):
        self.document['roles']['design']['category'] = 'Other'; self.save()
        self.skill.write_bytes(b'replaced')
        with self.assertRaisesRegex(Denied, 'source digest mismatch'):
            self.policy.verify()

    def test_own_mcp_tool_selection_changes_still_require_reopen(self):
        source = self.directory / 'mcp.json'
        source.write_text('{"tools":{"url":"https://example.org/mcp","enabled_tools":["one","two"]}}')
        self.document['roles']['lead']['mcp']['tools'] = {
            'source':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'tools':['one']}
        self.save(); self.policy = Policy(self.file, 'lead')
        self.document['roles']['lead']['mcp']['tools']['tools'] = ['two']; self.save()
        with self.assertRaisesRegex(Denied, 'policy changed'):
            self.policy.verify()

    def test_own_grants_reordering_does_not_change_permissions(self):
        second = self.directory / 'other/SKILL.md'; second.parent.mkdir(); second.write_bytes(b'other')
        self.document['roles']['lead']['skills'].append({'path':str(second),'sha256':hashlib.sha256(second.read_bytes()).hexdigest()})
        self.save(); self.policy = Policy(self.file, 'lead')
        self.document['roles']['lead']['skills'].reverse(); self.save()
        self.policy.verify()

    def test_a_removed_role_stays_denied(self):
        del self.document['roles']['lead']; self.save()
        with self.assertRaisesRegex(Denied, 'unknown managed provider'):
            self.policy.verify()


class CatalogRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def bridge(self):
        from types import SimpleNamespace
        with patch.dict(os.environ, {'PASEO_ALLOWLIST_PROVIDER':'unit','PASEO_ALLOWLIST_CWD':os.getcwd()}):
            bridge = Bridge(SimpleNamespace(provider='unit', file=Path('/trusted/policy.json')), ['app-server'])
        bridge.ready = True
        bridge.threads.add('approved-thread')
        bridge.failure = 'policy changed; reopen this Paseo session'
        bridge.native = SimpleNamespace(request=AsyncMock(return_value={'result':None}))
        return bridge

    async def test_successful_catalog_recheck_clears_a_latched_transient_failure(self):
        bridge = self.bridge()
        listing = {'cwd':os.getcwd(),'skills':[],'errors':[]}
        with patch('main.verify', AsyncMock(return_value=listing)):
            result = await bridge.skills({})
        self.assertEqual(result['result']['data'], [listing])
        self.assertIsNone(bridge.failure)

    async def test_session_rechecks_a_latched_failure_before_forwarding(self):
        bridge = self.bridge()
        with patch('main.verify', AsyncMock(return_value={'skills':[]})) as verify:
            await bridge.handle({'method':'thread/goal/get','params':{'threadId':'approved-thread'}})
        verify.assert_awaited_once()
        self.assertIsNone(bridge.failure)
        bridge.native.request.assert_awaited_once()

    async def test_a_failed_recheck_never_clears_the_latch_or_forwards(self):
        bridge = self.bridge()
        with patch('main.verify', AsyncMock(side_effect=Denied('role policy changed'))):
            with self.assertRaisesRegex(Denied, 'role policy changed'):
                await bridge.handle({'method':'thread/goal/get','params':{'threadId':'approved-thread'}})
        self.assertIsNotNone(bridge.failure)
        bridge.native.request.assert_not_called()


if __name__ == '__main__':
    unittest.main()
