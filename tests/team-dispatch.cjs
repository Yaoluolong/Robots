const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const filename = path.resolve(__dirname, '../server/dispatch.ts');
const mod = new Module(filename, module); mod.filename = filename; mod.paths = module.paths;
mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText, filename);
const {createTaskDispatcher} = mod.exports;

function fixture() {
  const metadata = {}, agents = new Map(), creations = [], deliveries = [], receipts = new Set();
  let loseCreate = false, loseSend = false, rejectSend = false;
  const make = (id, options = {}) => {
    const agent = {id,provider:'design',workspaceId:'workspace',title:'Planner · task',archivedAt:null,
      labels:{'paseo.parent-agent-id':'leader'},metadata:{'robots.member':'DESIGN'},...options};
    const handle = {id,refresh:async()=>({agent}),current:()=>agent,
      setMetadata:async patch=>Object.assign(agent.metadata,patch),
      send:async(text, options)=>{
        if (rejectSend) throw new Error('provider_not_ready');
        if (!receipts.has(options.messageId)) {receipts.add(options.messageId);deliveries.push({id,text,...options});}
        if (loseSend) {loseSend=false;throw new Error('request timeout');}
      }};
    agents.set(id,{agent,handle});return handle;
  };
  const workspace = {refresh:async()=>({metadata}),setMetadata:async patch=>Object.assign(metadata,JSON.parse(JSON.stringify(patch))),
    agents:{create:async options=>{
      creations.push(options);
      const h = agents.get(options.agentId)?.handle ?? make(options.agentId,{metadata:options.metadata});
      if (loseCreate) {loseCreate=false;throw new Error('request timeout');}
      return h;
    }}};
  const paseo = {workspaces:{ref:()=>workspace},agents:{
    ref:id=>agents.get(id)?.handle ?? {id,refresh:async()=>null},
    list:async()=>({entries:[...agents.values()].map(({agent})=>({agent})),pageInfo:{hasMore:false,nextCursor:null}})}};
  const input = {paseo,workspaceId:'workspace',leadId:'leader',turnId:'turn-1',
    task:{key:'task',profile:'DESIGN',task:'first work'},create:{title:'Planner · task',config:{provider:'design'}}};
  return {input,metadata,creations,deliveries,make,agents,
    loseCreate:()=>{loseCreate=true;},loseSend:()=>{loseSend=true;},rejectSend:v=>{rejectSend=v;}};
}

test('same task key continues the original member in a new turn', async()=>{
  const f=fixture(), dispatch=createTaskDispatcher();
  await dispatch(f.input);
  await dispatch({...f.input,turnId:'turn-2',task:{...f.input.task,task:'continue work'}});
  assert.equal(f.creations.length,1);assert.equal(f.creations[0].prompt,undefined);
  assert.equal(f.deliveries.length,2);assert.equal(f.deliveries[0].id,f.deliveries[1].id);
  assert.notEqual(f.deliveries[0].messageId,f.deliveries[1].messageId);
  assert.equal(f.deliveries[1].activeTurnBehavior,'queue');
});
test('concurrent repeated hooks and plugin restart deliver a dispatch once', async()=>{
  const f=fixture(), dispatch=createTaskDispatcher();
  await Promise.all([dispatch(f.input),dispatch(f.input)]);
  await createTaskDispatcher()(f.input);
  assert.equal(f.creations.length,1);assert.equal(f.deliveries.length,1);
});
test('legacy member is adopted instead of recreating an incompatible creation request', async()=>{
  const f=fixture();f.make('legacy');
  await createTaskDispatcher()(f.input);
  assert.equal(f.creations.length,0);assert.equal(f.deliveries[0].id,'legacy');
});
test('a task key cannot silently move to another profile', async()=>{
  const f=fixture(),dispatch=createTaskDispatcher();await dispatch(f.input);
  await assert.rejects(dispatch({...f.input,turnId:'turn-2',task:{...f.input.task,profile:'OTHER'}}),/profile|成员/);
  assert.equal(f.deliveries.length,1);
});
test('a lost create response recovers the same member without another creation', async()=>{
  const f=fixture();f.loseCreate();
  await assert.rejects(createTaskDispatcher()(f.input),/timeout/);
  await createTaskDispatcher()(f.input);
  assert.equal(f.creations.length,1);assert.equal(f.deliveries.length,1);
});
test('a lost send response retries the same message identity without duplicate work', async()=>{
  const f=fixture(), dispatch=createTaskDispatcher();f.loseSend();
  await assert.rejects(dispatch(f.input),/timeout/);
  const record=Object.values(f.metadata)[0];
  assert(Object.values(record.attempts).some(a=>a.state==='uncertain' && /timeout/.test(a.error)));
  await createTaskDispatcher()(f.input);
  assert.equal(f.deliveries.length,1);
  assert(Object.values(Object.values(f.metadata)[0].attempts).every(a=>a.state==='accepted'));
});
test('a retry in a new leader turn reuses an uncertain send and persists the alias', async()=>{
  const f=fixture(),dispatch=createTaskDispatcher();f.loseSend();
  await assert.rejects(dispatch(f.input),/timeout/);
  const retry={...f.input,turnId:'retry-turn'};
  await createTaskDispatcher()(retry);
  await createTaskDispatcher()(retry);
  assert.equal(f.deliveries.length,1);
});
test('an uncertain send cannot be replaced silently by different content', async()=>{
  const f=fixture(),dispatch=createTaskDispatcher();f.loseSend();
  await assert.rejects(dispatch(f.input),/timeout/);
  await assert.rejects(dispatch({...f.input,turnId:'retry-turn',task:{...f.input.task,task:'changed'}}),/未确认/);
  assert.equal(f.deliveries.length,1);
});
test('an old retry alias survives diagnostic history rotation', async()=>{
  const f=fixture(),dispatch=createTaskDispatcher();f.loseSend();
  await assert.rejects(dispatch(f.input),/timeout/);
  const retry={...f.input,turnId:'retry-turn'};await dispatch(retry);
  for (let i=0;i<105;i++) await dispatch({...f.input,turnId:'later-'+i,task:{...f.input.task,task:'step '+i}});
  const count=f.deliveries.length;
  await createTaskDispatcher()(retry);
  assert.equal(f.deliveries.length,count);
});
test('a send rejected before acceptance remains retryable with the original id', async()=>{
  const f=fixture(),dispatch=createTaskDispatcher();f.rejectSend(true);
  await assert.rejects(dispatch(f.input),/provider_not_ready/);assert.equal(f.deliveries.length,0);
  f.rejectSend(false);await dispatch(f.input);assert.equal(f.deliveries.length,1);
});
test('a repeated hook with changed content is rejected instead of reusing a receipt', async()=>{
  const f=fixture(),dispatch=createTaskDispatcher();await dispatch(f.input);
  await assert.rejects(dispatch({...f.input,task:{...f.input.task,task:'different'}}),/content|内容/);
  assert.equal(f.deliveries.length,1);
});
test('multiple matching legacy members are reported instead of guessing', async()=>{
  const f=fixture();f.make('one');f.make('two');
  await assert.rejects(createTaskDispatcher()(f.input),/multiple|多个/);
  assert.equal(f.creations.length,0);assert.equal(f.deliveries.length,0);
});

test("historical report requires the original dispatch ID, role, provider and agent",()=>{
  const {hasDispatchReceipt}=mod.exports;
  const key="robots.task."+require("node:crypto").createHash("sha256").update("leader\0task").digest("hex");
  const id="robots-dispatch-id";
  const agent={id:"member",provider:"design",metadata:{"robots.member":"design","robots.taskKey":"task"}};
  const metadata={[key]:{version:1,leadId:"leader",key:"task",profile:"design",agentId:"member",state:"ready",turns:{},
    updatedAt:"now",create:{title:"test",config:{provider:"design/model"}},attempts:{
      [id]:{turnId:"turn",messageId:id,taskHash:"test",state:"accepted",stage:"send",updatedAt:"now"}}}};
  assert(hasDispatchReceipt(metadata,"leader",agent,id));
  assert(!hasDispatchReceipt(metadata,"leader",agent,"other"));
  assert(!hasDispatchReceipt(metadata,"other",agent,id));
  for(const changed of [{id:"other"},{provider:"other"},{metadata:{...agent.metadata,"robots.member":"other"}}]) {
    assert(!hasDispatchReceipt(metadata,"leader",{...agent,...changed},id));
  }
  metadata[key].attempts[id].state="uncertain";
  assert(!hasDispatchReceipt(metadata,"leader",agent,id));
});
