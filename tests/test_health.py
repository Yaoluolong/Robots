import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from health import audit, role_issue


class RoleHealthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.directory = self.home / 'role-allowlist'
        (self.directory / 'bundle/launcher').mkdir(parents=True)
        self.launcher = self.directory / 'bundle/launcher/main.py'
        self.launcher.write_text('# launcher fixture\n')
        self.skill = self.home / 'skills/design/SKILL.md'
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text('---\nname: design\n---\nDesign instructions\n')
        self.mcp = self.home / 'servers.json'
        self.mcp.write_text('{"docs":{"url":"https://example.org/mcp"}}')
        pin = lambda path, key: {key:str(path), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        skill, mcp = pin(self.skill, 'path'), pin(self.mcp, 'source')
        self.policy = {'version':1, 'codex':sys.executable, 'roles':{
            'design':{'profile':'DESIGN', 'skills':[skill], 'mcp':{'docs':mcp}}}}
        self.config = {'pluginsEnabled':True, 'plugins':{'codex-role-allowlist':{'enabled':True}},
                       'daemon':{'agentProfiles':[{'id':'DESIGN','provider':'design','name':'Design','model':'test-model'}]},
                       'agents':{'providers':{'design':{'extends':'codex','command':[
                           sys.executable,str(self.launcher),str(self.directory/'policy.json'),'design']}}}}
        self.save()
        (self.directory / 'sources.json').write_text(json.dumps([
            {'kind':'skill','name':'','ref':skill},{'kind':'mcp','name':'docs','ref':mcp}]))

    def save(self):
        for path, value in [(self.directory/'policy.json',self.policy),(self.home/'config.json',self.config)]:
            path.write_text(json.dumps(value)); path.chmod(0o600)

    def test_all_role_checks_are_read_only(self):
        before = {p:p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        report = audit(self.home, roles_only=True)
        self.assertTrue(report['ok'], report)
        self.assertEqual(report['roles'][0]['issue'], None)
        self.assertEqual(before, {p:p.read_bytes() for p in self.home.rglob('*') if p.is_file()})

    def test_skill_drift_is_actionable_before_a_task_is_created(self):
        self.skill.write_text('changed')
        issue = role_issue(self.home, 'design')
        self.assertIn('技能 design', issue)
        self.assertFalse(audit(self.home, roles_only=True)['ok'])

    def test_mcp_drift_is_named_and_is_never_automatically_accepted(self):
        before = (self.directory/'policy.json').read_bytes()
        self.mcp.write_text('{"docs":{"url":"https://changed.example.org/mcp"}}')
        self.assertIn('MCP docs', role_issue(self.home, 'design'))
        report = audit(self.home)
        self.assertFalse(next(x for x in report['sources'] if x['kind']=='mcp')['ok'])
        self.assertEqual((self.directory/'policy.json').read_bytes(), before)

    def test_ambiguous_profiles_and_wrong_launcher_binding_fail(self):
        self.config['daemon']['agentProfiles'].append({'id':'ANOTHER','provider':'design','model':'test-model'})
        self.save(); self.assertIn('绑定', role_issue(self.home, 'design'))
        self.config['daemon']['agentProfiles'].pop()
        self.config['agents']['providers']['design']['command'][-1] = 'other'
        self.save(); self.assertIn('启动入口', role_issue(self.home, 'design'))

    def test_missing_executable_and_invalid_model_fail_early(self):
        self.config['agents']['providers']['design']['command'][0] = '/nonexistent/python'
        self.save(); self.assertIn('解释器', role_issue(self.home, 'design'))
        self.config['agents']['providers']['design']['command'][0] = sys.executable
        self.config['daemon']['agentProfiles'][0]['model'] = ''
        self.save(); self.assertIn('模型', role_issue(self.home, 'design'))

    def test_diagnostics_do_not_expose_endpoint_credentials(self):
        self.mcp.write_text('{"docs":{"url":"https://example.org/mcp?key=private-token"}}')
        self.policy['roles']['design']['mcp']['docs']['sha256'] = hashlib.sha256(self.mcp.read_bytes()).hexdigest()
        self.save()
        report = audit(self.home)
        self.assertIn('MCP docs', report['roles'][0]['issue'])
        self.assertNotIn('private-token', json.dumps(report))

    def test_unrelated_config_fields_do_not_break_valid_grants(self):
        self.config['unrelated'] = {'projectTrust':'updated'}
        self.save()
        self.assertIsNone(role_issue(self.home, 'design'))


if __name__ == '__main__':
    unittest.main()
