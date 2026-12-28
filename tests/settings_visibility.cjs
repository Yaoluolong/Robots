const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const Module = require('node:module');
const ts = require('typescript');
const visibility = require('../tools/settings_visibility.cjs');
const filename = require('node:path').resolve(__dirname, '../server/settings-visibility.ts');
const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const backend = new Module(filename, module);
backend.filename = filename;
backend.paths = module.paths;
backend._compile(compiled, filename);
const { managedSettingsBindings } = backend.exports;
const home = '/test-host';
const policy = { version: 1, roles: { 'arbitrary-provider': { profile: 'stable-profile' } } };
const hidden = { id: 'stable-profile', provider: 'arbitrary-provider', name: 'Renamed role', systemPrompt: 'preserve' };
const ordinary = { id: 'ordinary', provider: 'game-role-ordinary' };
const config = () => ({ daemon: { agentProfiles: [ordinary, hidden] }, agents: { providers: {
  'arbitrary-provider': { command: ['/python', '/bundle/launcher/main.py', home + '/role-allowlist/policy.json', 'arbitrary-provider'] },
} } });
const bindings = managedSettingsBindings(home, config(), policy);

test('identifies real bindings regardless of names; no matching by prefix', () => {
  assert.deepEqual(bindings, [{ profile: hidden.id, provider: hidden.provider }]);
  assert.deepEqual(visibility.visibleProfiles([ordinary, hidden], bindings), [ordinary]);
  assert.deepEqual(visibility.visibleProviders([{ provider: hidden.provider }, { provider: ordinary.provider }, { provider: 'codex' }], bindings),
    [{ provider: ordinary.provider }, { provider: 'codex' }]);
});
test('broken, ambiguous, cross-host and missing policy bindings remain visible for repair', () => {
  const missing = config(); missing.daemon.agentProfiles.pop();
  const duplicate = config(); duplicate.daemon.agentProfiles.push({ id: 'another', provider: hidden.provider });
  const wrong = config(); wrong.agents.providers[hidden.provider].command[3] = 'other';
  for (const c of [missing, duplicate, wrong]) assert.deepEqual(managedSettingsBindings(home, c, policy), []);
  assert.deepEqual(managedSettingsBindings('/another-host', config(), policy), []);
  assert.deepEqual(managedSettingsBindings(home, config(), { version: 1, roles: {} }), []);
  assert.throws(() => managedSettingsBindings(home, config(), { version: 2, roles: {} }));
  assert.deepEqual(visibility.visibleProfiles([hidden], []), [hidden]);
});
test('native save/reorder/create/delete preserves hidden records, prompts and slots', () => {
  const a = { id: 'a', provider: 'codex' }, b = { id: 'b', provider: 'claude' };
  const before = [a, hidden, b];
  const saved = { ...a, name: 'edited' };
  assert.deepEqual(visibility.mergeVisibleProfiles(before, [b, saved], bindings), [b, hidden, saved]);
  assert.deepEqual(visibility.mergeVisibleProfiles(before, [a], bindings), [a, hidden]);
  const added = { id: 'new', provider: 'codex' };
  assert.deepEqual(visibility.mergeVisibleProfiles(before, [a, b, added], bindings), [a, hidden, b, added]);
  assert.deepEqual(before, [a, hidden, b]);
  assert.equal(visibility.mergeVisibleProfiles(before, [], bindings)[0], hidden);
});

test('chat picker hides bound roles in both provider and profile search inputs', () => {
  const normal = {id:'codex', label:'Codex'};
  const similarlyNamed = {id:ordinary.provider,label:'Renamed role'};
  const robot = {id:hidden.provider,label:hidden.name,modelSelection:{kind:'models',rows:[]}};
  const providers = [robot,normal,similarlyNamed], profiles = {rows:[hidden,ordinary],target:'draft'};
  const menu = visibility.composerCatalog(providers,profiles,'codex',bindings,'Current');
  assert.deepEqual(menu.providers,[normal,similarlyNamed]);
  assert.deepEqual(menu.profiles,{rows:[ordinary],target:'draft'});
  assert.equal(visibility.composerCatalog(providers,profiles,'codex',[],'Current').providers,providers);
  assert.equal(profiles.rows.length,2);
});

test('current role retains its native provider, model IDs and loading/error state', () => {
  const row = {provider:hidden.provider,providerLabel:hidden.name,modelId:'test',favoriteKey:'role:test'};
  const active = {id:hidden.provider,label:hidden.name,modelSelection:{kind:'models',rows:[row]}};
  const normal = {id:'codex',label:'Codex'};
  const project = active => visibility.composerCatalog([active,normal],null,active.id,bindings,'Codex · 当前会话');
  const menu = project(active);
  assert.equal(menu.profiles,null);
  assert.deepEqual(menu.providers[0],{...active,label:'Codex · 当前会话',modelSelection:{
    kind:'models',rows:[{...row,providerLabel:'Codex · 当前会话'}]}});
  assert.equal(menu.providers[1],normal);
  assert.equal(row.providerLabel,hidden.name);
  for (const kind of ['loading','error']) {
    const modelSelection={kind};
    assert.equal(project({...active,modelSelection}).providers[0].modelSelection,modelSelection);
  }
});
