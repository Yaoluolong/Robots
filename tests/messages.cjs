const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");

function load(file) {
  const source = fs.readFileSync(path.resolve(__dirname, "..", file), "utf8");
  const exports = {};
  const {outputText} = ts.transpileModule(source, {
    compilerOptions: {module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022},
  });
  vm.runInNewContext(outputText, {exports,require:()=>({defineTranslations:resources=>resources})});
  return exports;
}

test("both locales cover all guardrails, access controls and interpolation fields", ()=>{
  const {messages:{resources},enforcementLabels} = load("client/messages.ts");
  const en=resources.en, zh=resources["zh-CN"];
  assert.deepEqual(Object.keys(en).sort(), Object.keys(zh).sort());
  const fields = s => (s.match(/{{\w+}}/g) ?? []).sort();
  for (const key of Object.keys(en)) {
    assert.ok(en[key].trim() && zh[key].trim(), key);
    assert.deepEqual(fields(en[key]),fields(zh[key]),key);
  }
  for (const key of [...Object.values(enforcementLabels), "guardEnabled", "guardWrite", "guardMcp",
    "capPending", "capReview", "capApproved", "capDenied", "capRevoke", "capOnce", "capTask", "capSession"]) {
    assert.ok(en[key] && zh[key]);
    assert.doesNotMatch(en[key],/[\u4e00-\u9fff]/);
    assert.match(zh[key],/[\u4e00-\u9fff]/);
  }
  assert.match(en.guardGateHint, /cannot check/);
  assert.match(zh.guardGateHint, /不经过此网关/);
});

test("guardrail diagnostics translate the reason without changing role text", ()=>{
  const {diagnostic}=load("shared/diagnostics.ts");
  const reason="仅允许单条安全只读命令，禁止拼接、重定向和解释器";
  assert.match(diagnostic(reason,"en"), /read-only command/);
  assert.equal(diagnostic(reason,"zh-CN"),reason);
  assert.equal(diagnostic("My role "+reason,"en"),"My role "+reason);
});
