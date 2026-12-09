const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const ts = require("typescript");

function setup() {
  const source = fs.readFileSync(path.join(__dirname, "../client/model-picker.ts"), "utf8");
  const exports = {};
  let timer;
  vm.runInNewContext(ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022}}).outputText, {
    exports, require:()=>({settingsVisibilityRpc:{}}),
    setTimeout:callback=>{timer = callback; return 1;}, clearTimeout:()=>{timer = undefined;},
  });
  return {register:exports.registerRobotModelFilter, tick:()=>timer?.(), scheduled:()=>Boolean(timer)};
}
const settled = () => new Promise(resolve => setImmediate(resolve));

test("older clients never issue a filter RPC", () => {
  const {register, scheduled} = setup();
  register({rpc:()=>assert.fail("unexpected RPC")})();
  assert.equal(scheduled(), false);
});

test("filters real bound IDs, drops stale entries on errors and releases the timer", async () => {
  const {register,tick,scheduled} = setup();
  const active = new Set();
  let bindings = [{provider:"owned-provider", profile:"owned-profile"}];
  const stop = register({
    rpc:async()=>{if (!bindings) throw Error("offline"); return {bindings};},
    addModelPickerFilter:filter=>{active.add(filter);return ()=>{active.delete(filter);};},
  });
  await settled();
  const first = [...active][0];
  assert.equal(first.hiddenProfileIds[0],"owned-profile");
  assert.equal(first.hiddenProviderIds[0],"owned-provider");
  await tick();
  assert.equal([...active][0],first);
  bindings = null;
  await tick();
  assert.equal(active.size,0);
  bindings = [{provider:"new-provider",profile:"new-profile"}];
  await tick();
  assert.equal([...active][0].hiddenProfileIds[0],"new-profile");
  stop();
  assert.equal(active.size,0);
  assert.equal(scheduled(),false);
});

test("an in-flight read cannot register after unload", async () => {
  const {register,scheduled} = setup();
  let finish;
  const stop = register({
    rpc:()=>new Promise(resolve=>{finish = resolve;}),
    addModelPickerFilter:()=>assert.fail("registration after unload"),
  });
  stop();
  finish({bindings:[{provider:"owned",profile:"one"}]});
  await settled();
  assert.equal(scheduled(),false);
});
