const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const Module = require("node:module");
const { test } = require("node:test");
const ts = require("typescript");

test("reopen reuses an identical wrap and rejects a substituted launch binding", async t => {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "robots-reopen-")));
  const oldHome = process.env.PASEO_HOME;
  process.env.PASEO_HOME = home;
  t.after(() => {
    if (oldHome === undefined) delete process.env.PASEO_HOME;
    else process.env.PASEO_HOME = oldHome;
    fs.rmSync(home, {recursive:true, force:true});
  });
  const roleDir = path.join(home, "role-allowlist");
  fs.mkdirSync(roleDir);
  const policy = path.join(roleDir, "policy.json");
  const command = ["/python", path.join(roleDir, "bundle/launcher/main.py"), policy, "robot"];
  fs.writeFileSync(policy, JSON.stringify({roles:{robot:{profile:"id"}}}));
  function saveConfig() {
    fs.writeFileSync(path.join(home, "config.json"), JSON.stringify({
      daemon:{agentProfiles:[{id:"id", provider:"robot"}]}, agents:{providers:{robot:{command}}},
    }));
  }
  saveConfig();
  const filename = path.resolve(__dirname, "../index.server.ts");
  const mod = new Module(filename, module);
  const originalRequire = mod.require.bind(mod);
  mod.require = id => {
    if (id === "./shared/team") return {nativeEngines:["claude","antigravity","pi","copilot","opencode"]};
    if (id === "./server/team") return {registerTeam:()=>({caps:{open:async()=>undefined},instructions:async()=>"team prompt"})};
    if (id === "./server/install") return {runtimeInstaller:()=>async()=>{}};
    if (id.startsWith("./")) return {};
    return originalRequire(id);
  };
  mod._compile(ts.transpileModule(fs.readFileSync(filename, "utf8"), {
    compilerOptions:{module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022},
  }).outputText, filename);
  let open;
  mod.exports.default({handle(){}, registerSettings(){}, addHook(name, fn){open = fn; return ()=>{};}});
  const request = {provider:"robot", cwd:home, metadata:{"robots.lead":"id"}};
  const initial = await open({request}, {});
  assert.deepEqual(initial.wrap, [...command, "--bound-command", home]);
  assert.deepEqual(await open({request:initial}, {}), initial);
  await assert.rejects(open({request:{...initial, wrap:["/other"]}}, {}), /Conflicting launch/);
  const shared = {provider:"claude", cwd:home, metadata:{"robots.lead":"robot-native-"+"a".repeat(32)},
    appendSystemPrompt:["existing host instruction"]};
  const native = await open({request:shared}, {});
  assert.deepEqual(native.appendSystemPrompt, ["existing host instruction", "team prompt"]);
  assert.equal(native.wrap, undefined);
  assert.equal(native.env, undefined);
  assert.equal(await open({request:native}, {}), undefined);
  assert.equal(await open({request:{...shared,metadata:{}}}, {}), undefined);
  assert.equal(await open({request:{...shared,purpose:"history"}}, {}), undefined);
  await assert.rejects(open({request:{...shared,capabilities:{appendSystemPrompt:false}}}, {}), /不支持负责人指令/);
  command[1] = path.join(home, "elsewhere/launcher/main.py");
  saveConfig();
  await assert.rejects(open({request}, {}), /Invalid allowlist launcher binding/);
});
