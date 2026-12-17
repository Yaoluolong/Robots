const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const filename = path.resolve(__dirname, '../server/reports.ts');
const mod = new Module(filename, module);
mod.filename = filename;
mod.paths = module.paths;
mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText, filename);
const {createReportDelivery} = mod.exports;

function fixture(language) {
  const metadata={}, sent=new Map();
  let delivery=createReportDelivery(), dropResponse=false;
  const workspace={id:'w', refresh:async()=>({metadata:structuredClone(metadata)}),
    setMetadata:async patch=>Object.assign(metadata,structuredClone(patch))};
  const leader={id:'lead',send:async(body,{messageId})=>{
    if (sent.has(messageId)) assert.equal(sent.get(messageId),body);
    sent.set(messageId,body);
    if (dropResponse) {dropResponse=false;throw Error('lost response');}
  }};
  return {sent, metadata, leader, loseAck(){dropResponse=true},reload(){delivery=createReportDelivery()},
    report:(turnId,text,options={})=>delivery.receive({workspace,leader,language},{turnId,text,memberId:'member',profile:'qa',
      task:'test',outcome:{kind:'completed'},...options}),
    finish:(...ids)=>delivery.leaderFinished({workspace,leader,language},structuredClone(metadata),new Set(ids)),
    last:()=>[...sent.keys()].at(-1)};
}

test('one outstanding notice per task across concurrent updates and a reload',async()=>{
  const f=fixture();await f.report('1','alpha');
  await Promise.all([f.report('2','alpha'), f.report('3','beta'), f.report('4','gamma')]);
  assert.equal(f.sent.size,1);
  f.reload(); await f.finish('unrelated');
  assert.equal(f.sent.size,1);
  await f.finish(f.last()); assert.equal(f.sent.size,2);
  assert.match(f.sent.get(f.last()),/合并 2 次更新[\s\S]*beta[\s\S]*gamma/);
  await f.finish(f.last());await f.report('5','gamma');assert.equal(f.sent.size,2);
  await f.report('6','gamma',{assignment:'robots-dispatch-new'});assert.equal(f.sent.size,3);
  await f.report('7','gamma',{task:'other'});assert.equal(f.sent.size,4);
});
test('lost response is reconciled by the actual leader receipt, or retried with a stable envelope',async()=>{
  const f=fixture();f.loseAck();
  await assert.rejects(f.report('1','alpha'),/lost response/); f.reload();
  await f.finish(f.last()); await f.report('2','beta');assert.equal(f.sent.size,2);
  await f.finish(f.last()); f.loseAck();
  await assert.rejects(f.report('3','gamma'),/lost response/); f.reload();
  await f.report('4','delta');assert.equal(f.sent.size,3);
  await f.finish(f.last());assert.match(f.sent.get(f.last()),/delta/);
});
test('empty successes are silent, failures, cancellations and recovery remain distinct',async()=>{
  const f=fixture();await f.report('0','   ');assert.equal(f.sent.size,0);
  await f.report('1','done');await f.finish(f.last());
  const failed={outcome:{kind:'failed',error:{code:'E_ACCESS',message:'denied'}}};
  await f.report('2','denied',failed);await f.finish(f.last());
  await f.report('3','denied',failed);assert.equal(f.sent.size,2);
  await f.report('4','cancel reason',{outcome:{kind:'canceled',reason:'cancel reason'}});
  assert.match(f.sent.get(f.last()),/执行已取消[\s\S]*cancel reason/);
  await f.finish(f.last());await f.report('5','done');assert.equal(f.sent.size,4);
});
test('a held native receipt blocks flushing until drained, while user-owned queue items are untouched',async()=>{
  const f=fixture(); await f.report('1','alpha');
  const item={id:f.last()};const items=[item,{id:'user-note'}];f.leader.queue={list:async()=>({items})};
  await f.report('2','beta');await f.finish();assert.equal(f.sent.size,1);
  items.shift();await f.finish();assert.equal(f.sent.size,2);
  assert.deepEqual(items,[{id:'user-note'}]);
});


test('English reports combine pending updates and preserve member-written text', async()=>{
  const f=fixture("en");
  await f.report("a","用户写的文字");
  assert.match(f.sent.get(f.last()), /Member report \(qa, Turn completed\).*用户写的文字/s);
  await f.report("b","Beta"); await f.report("c","Gamma"); await f.finish(f.last());
  assert.match(f.sent.get(f.last()), /2 updates combined.*Beta.*Gamma/s);
});

test('a silent follow-up does not inherit the previous assignment outcome',async()=>{
  const f=fixture();
  await f.report('1','done',{assignment:'old'});
  await f.report('2','',{assignment:'next'});
  const [record]=Object.values(f.metadata);
  assert.equal(record.assignment,'next');
  assert.equal(record.lastKind,null);
  assert.equal(f.sent.size,1);
});
