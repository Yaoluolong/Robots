const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const Module = require('node:module');
const ts = require('typescript');
const filename = require('node:path').resolve(__dirname, '../client/team-selection.ts');
const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const mod = new Module(filename, module);
mod._compile(compiled, filename);
const { syncTeamSelection } = mod.exports;

function fixture({available = true, fail} = {}) {
  let state = {provider:'codex', model:'old', thinking:'medium', mode:'chat'};
  const calls = [];
  let pending = null;
  return {
    calls, state:() => state, active:() => true,
    pause:async () => { if (pending) { state = {...state, ...pending}; pending = null; } },
    refresh:async provider => { calls.push(['refresh', provider]); available = true; },
    read:() => {
      const provider = state.provider;
      return {agent:state,
        setProvider:async value => {
          calls.push(['provider', value]);
          if (fail) throw new Error(fail);
          if (!available) throw new Error('Unknown or unavailable provider: ' + value);
          pending = {provider:value, model:'default', thinking:'medium', mode:'auto-review'};
        },
        setModel:async value => {
          assert.equal(provider, state.provider, 'model command used a stale provider snapshot');
          calls.push(['model', value]); pending = {model:value};
        },
        setThinking:async value => { calls.push(['thinking',value]); pending = {thinking:value}; },
        setMode:async value => { calls.push(['mode',value]); pending = {mode:value}; },
      };
    },
  };
}
const desired = {provider:'game-role-lead', model:'gpt-6.2-astra', thinking:'high'};

test('refreshes a stale catalog once, retries, and uses the new composer for model and thinking', async () => {
  const f = fixture({available:false});
  await syncTeamSelection({...f, desired});
  assert.equal(f.calls.filter(c => c[0] === 'refresh').length, 1);
  assert.deepEqual(f.state(), {...desired, mode:'auto-review'});
});
test('cancels an obsolete selection before applying its model', async () => {
  const f = fixture();
  let active = true;
  await syncTeamSelection({...f, desired, active:() => active,
    pause:async () => { await f.pause(); active = false; }});
  assert(!f.calls.some(c => c[0] === 'model'));
});
test('restores the ordinary workspace provider, model, thinking and mode', async () => {
  const f = fixture(); const original = {...f.state()};
  await syncTeamSelection({...f, desired});
  await syncTeamSelection({...f, desired:original});
  assert.deepEqual(f.state(), original);
});
test('does not refresh or change settings that already match', async () => {
  const f = fixture();
  await syncTeamSelection({...f, desired:{...f.state()}});
  assert.deepEqual(f.calls, []);
});
test('reports real failures without retrying unrelated errors', async () => {
  const f = fixture({fail:'Connection closed'});
  await assert.rejects(syncTeamSelection({...f, desired}), /Connection closed/);
  assert.equal(f.calls.length, 1);
});
test('bounds unavailable-provider retries instead of hanging the selection', async () => {
  const f = fixture({fail:'Unknown or unavailable provider: missing'});
  await assert.rejects(syncTeamSelection({...f, desired}), /unavailable provider/);
  assert.equal(f.calls.filter(c => c[0] === 'refresh').length, 1);
  assert.equal(f.calls.filter(c => c[0] === 'provider').length, 100);
});
