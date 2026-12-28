const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
let health = new Map(), native = [];
function load(relative, overrides={}) {
  const filename = path.resolve(__dirname,relative);
  const mod = new Module(filename,module);
  mod.filename=filename; mod.paths=module.paths;
  const normalRequire=mod.require.bind(mod);
  mod.require=id=>overrides[id] ?? normalRequire(id);
  mod._compile(ts.transpileModule(fs.readFileSync(filename,'utf8'),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
  }).outputText,filename);
  return mod.exports;
}
const {registerTeam}=load('../server/team.ts',{
  "../shared/capabilities":load("../shared/capabilities.ts"),
  // These roster fixtures have no Python launcher or real policy. Exercise
  // the capability service against a provisioned bundle in capabilities.cjs.
  "./capabilities":{approvalInstructions:"robots-capability-decision",approvalInstructionsEn:"robots-capability-decision",createCapabilities:()=>({
    dispatch:async()=>{},close:async()=>{},decide:async()=>false,member:async()=>({handled:false}),
  })},
  '../shared/team':load('../shared/team.ts'),
  '../shared/diagnostics':load('../shared/diagnostics.ts'),
  './health':{readRoleHealth:async()=>({managed:health,native}),checkNativeProviders:async()=>{}},
  './reports':load('../server/reports.ts'),
  './dispatch':load('../server/dispatch.ts'),
});
const {boardTasks}=load('../client/team-board.ts');

function fixture(t) {
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'robots-team-health-'));
  t.after(()=>fs.rmSync(home,{recursive:true,force:true}));
  fs.mkdirSync(path.join(home,'role-allowlist'));
  const file=path.join(home,'role-allowlist/policy.json');
  const profiles=[{id:'LEAD',provider:'lead',name:'Leader',model:'test'},
    {id:'DESIGN',provider:'design',name:'Planner',model:'test'},
    {id:'QA',provider:'qa',name:'Tester',model:'test'},
    {id:'EXTERNAL',provider:'other',name:'Other',model:'test'}];
  const policy={roles:Object.fromEntries(profiles.map(p=>[p.provider,{profile:p.id,category:p.id==='EXTERNAL'?'Sales':'Game'}]))};
  const config={daemon:{agentProfiles:profiles},agents:{providers:Object.fromEntries(profiles.map(p=>[
    p.provider,{command:['/python','/bundle/launcher/main.py',file,p.provider]}]))}};
  fs.writeFileSync(file,JSON.stringify(policy));
  fs.writeFileSync(path.join(home,'config.json'),JSON.stringify(config));
  native = [];
  health = new Map(profiles.map(p=>[p.provider,{provider:p.provider,ok:true,issue:null}]));
  const hooks=new Map();
  const team=registerTeam({addHook:(name,handler)=>{hooks.set(name,handler);return()=>{};}},home);
  return {hooks,team,home};
}

test('archived launchers never appear as active leads or delegates', async t=>{
  const {team,home,hooks}=fixture(t);
  const file=path.join(home,'role-allowlist/policy.json');
  const policy=JSON.parse(fs.readFileSync(file,'utf8'));
  policy.roles.design.archived=true;
  fs.writeFileSync(file,JSON.stringify(policy));
  assert.equal(await team.instructions('design','DESIGN'),undefined);
  assert(!(await team.instructions('lead','LEAD')).includes('Planner'));
  assert(!(await team.instructions('lead','LEAD',['DESIGN'])).includes('Planner'));
  await assert.rejects(hooks.get('workspace.create.before')({
    request:{metadata:{'robots.team':{lead:'LEAD',members:['DESIGN']}}}
  }),/成员/);
});

test('unhealthy members are omitted from the lead instructions', async t=>{
  const {team}=fixture(t);
  health.set('design',{provider:'design',ok:false,issue:'MCP node_repl 来源已变更'});
  assert(!((await team.instructions('lead','LEAD')).includes('Planner')));
  health.set('design',{provider:'design',ok:true,issue:null});
  assert((await team.instructions('lead','LEAD')).includes('Planner'));
});
test('a stale member source blocks creation with the exact role and source before touching a workspace', async t=>{
  const {hooks}=fixture(t);
  health.set('design',{provider:'design',ok:false,issue:'MCP node_repl 来源已变更'});
  await assert.rejects(hooks.get('agent.create.before')({request:{config:{provider:'design'},
    metadata:{'robots.member':'DESIGN'}}},{paseo:{}}), /Planner配置不可用：MCP node_repl/);
});
test('an unhealthy lead is rejected before workspace creation', async t=>{
  const {hooks}=fixture(t);
  health.set('lead',{provider:'lead',ok:false,issue:'技能来源失效'});
  await assert.rejects(hooks.get('workspace.create.before')({request:{metadata:{'robots.team':{lead:'LEAD'}}}}), /负责人配置不可用/);
});
test('a healthy direct member launch continues without changing its requested configuration', async t=>{
  const {hooks}=fixture(t);
  const request={config:{provider:'design',modeId:'auto-review'},metadata:{'robots.member':'DESIGN'}};
  const original=JSON.stringify(request);
  assert.equal(await hooks.get('agent.create.before')({request},{paseo:{}}), undefined);
  assert.equal(JSON.stringify(request), original);
});

test('the turn-after hook sends same-key follow-ups to the existing member', async t=>{
  const {hooks}=fixture(t), sent=[], notices=[];
  const metadata={'robots.team':{lead:'LEAD'},'robots.leaderAgent':'leader'};
  let turnId='one', task='first follow-up';
  const existing={id:'member',provider:'design',workspaceId:'workspace',title:'Planner · task',
    labels:{'paseo.parent-agent-id':'leader'},metadata:{'robots.member':'DESIGN'},archivedAt:null};
  const child={id:'member',refresh:async()=>({agent:existing}),send:async(text,options)=>sent.push({text,...options})};
  const leader={id:'leader',send:async text=>notices.push(text),timeline:{refetch:async()=>({entries:[{
    turnId,item:{type:'assistant_message',text:'```robots-task\n'+JSON.stringify({profile:'DESIGN',key:'task',task})+'\n```'},
  }]})}};
  const workspace={refresh:async()=>({metadata}),setMetadata:async patch=>Object.assign(metadata,patch),
    agents:{create:async()=>{throw new Error('must reuse member');}}};
  const paseo={workspaces:{ref:()=>workspace},agents:{ref:id=>id==='leader'?leader:child,
    list:async()=>({entries:[{agent:existing}],pageInfo:{hasMore:false,nextCursor:null}})}};
  const event=()=>({agent:{id:'leader',provider:'lead',workspaceId:'workspace',metadata:{'robots.lead':'LEAD'}},turnId,outcome:{kind:'completed'}});
  await hooks.get('agent.turn.after')(event(),{paseo});
  turnId='two';task='second follow-up';await hooks.get('agent.turn.after')(event(),{paseo});
  assert.equal(notices.length,0);assert.deepEqual(sent.map(s=>s.text),['first follow-up','second follow-up']);
  assert.notEqual(sent[0].messageId,sent[1].messageId);
});

test('fixed rosters round-trip through workspace, agent and launch instructions, including solo', async t=>{
  const {hooks,team}=fixture(t);
  const before=members=>hooks.get('workspace.create.before')({request:{
    metadata:{'robots.team':{lead:'LEAD',members}},agent:{}}});
  for (const members of [['QA'],[]]) {
    const {metadata}=await before(members);
    const paseo={workspaces:{ref:()=>({refresh:async()=>({metadata})})}};
    const lead=await hooks.get('agent.create.before')({request:{workspaceId:'w',config:{provider:'lead'}}},{paseo});
    assert.deepEqual(lead.metadata['robots.members'],members);
    const instructions=await team.instructions('lead','LEAD',lead.metadata['robots.members']);
    assert(!instructions.includes('Planner') && !instructions.includes('Other'));
    assert.equal(instructions.includes('Tester'),members.includes('QA'));
  }
  for (const members of [['LEAD'],['QA','QA'],['EXTERNAL'],['missing'],null]) {
    await assert.rejects(before(members));
  }
  health.set('qa',{ok:false,issue:'失效'});
  await assert.rejects(before(['QA']),/Tester配置不可用/);
  await before(undefined);
});

function batch(t,members) {
  const {hooks}=fixture(t);
  const metadata={'robots.team':{lead:'LEAD',members},'robots.leaderAgent':'leader'};
  const notices=[], calls=[], created=[], agents=new Map();
  let payload;
  const leader={id:'leader',send:async text=>notices.push(text),timeline:{refetch:async()=>({entries:[{
    turnId:'one',item:{type:'assistant_message',text:'```robots-task\n'+JSON.stringify(payload)+'\n```'},
  }]})}};
  const workspace={id:'w',refresh:async()=>({metadata:structuredClone(metadata)}),
    setMetadata:async patch=>Object.assign(metadata,structuredClone(patch)),
    agents:{create:async create=>{
      created.push(create);
      const handle={id:create.agentId,send:async (text,opts)=>{
        calls.push({text,...opts});
        if (text==='fail') throw Error('provider error token=secret123');
      }};
      agents.set(handle.id,handle);
      return handle;
    }}};
  const paseo={workspaces:{ref:()=>workspace},agents:{
    ref:id=>id==='leader' ? leader : agents.get(id) ?? {refresh:async()=>null},
    list:async()=>({entries:[],pageInfo:{hasMore:false}})}};
  return {notices,calls,created,metadata,run:tasks=>{
    payload=tasks;
    return hooks.get('agent.turn.after')({turnId:'one',outcome:{kind:'completed'},
      agent:{id:'leader',provider:'lead',workspaceId:'w',metadata:{'robots.lead':'LEAD'}}},{paseo});
  }};
}
const one={profile:'DESIGN',key:'plan',task:'design'}, two={profile:'QA',key:'test',task:'check'};
test('reject invalid batches before creating any members', async t=>{
  for (const tasks of [[],[one,one],[one,two],[one,{...two,profile:'EXTERNAL'}],
    [one,{...two,task:''}],Array.from({length:5},(_,i)=>({...one,key:'t'+i}))]) {
    const f=batch(t,['DESIGN']);
    await f.run(tasks);
    assert.equal(f.notices.length,1);
    assert(!Object.keys(f.metadata).some(k=>k.startsWith('robots.task.')));
    assert.equal(f.calls.length,0);
  }
  const solo=batch(t,[]);
  await solo.run(one);
  assert.equal(solo.calls.length,0);
});
test('replaying a batch keeps distinct receipts and does not resend',async t=>{
  const f=batch(t);
  await f.run([one,two]); await f.run([one,two]);
  assert.deepEqual(f.notices,[]);
  assert.equal(f.calls.length,2);
  assert.equal(new Set(f.calls.map(c=>c.messageId)).size,2);
  assert(f.calls.every(c=>c.activeTurnBehavior==='queue'));
  assert.equal(boardTasks(f.metadata,'leader').rows.length,2);
});
test('one failed send has its own state and a single sanitized summary',async t=>{
  const f=batch(t);
  await f.run([one,{...two,task:'fail'}]);
  assert.equal(f.notices.length,1);
  assert.match(f.notices[0],/plan .*已接收[\s\S]*test .*未确认/);
  assert(!f.notices[0].includes('secret123'));
  const rows=boardTasks(f.metadata,'leader').rows;
  assert.equal(rows.find(r=>r.key==='test').group,'attention');
  assert.equal(rows.find(r=>r.key==='plan').group,'waiting');
});
test('board requires a matching assignment, task, parent and member, and never projects raw bodies',async t=>{
  const f=batch(t);
  await f.run(one);
  const [record]=Object.entries(f.metadata).filter(([key])=>key.startsWith('robots.task.')).map(([,r])=>r);
  const report={memberId:record.agentId,profile:'DESIGN',task:'plan',leadId:'leader',assignment:f.calls[0].messageId,
    lastKind:'completed',count:0,awaiting:'receipt',sending:null};
  const row=patch=>boardTasks({...f.metadata,'robots.report.x':{...report,...patch}},'leader').rows[0];
  for (const patch of [{assignment:'prior'},{task:'other'},{leadId:'other'},{profile:'QA'},{memberId:'other'},{lastKind:null}])
    assert.equal(row(patch).group,'waiting');
  assert.equal(row({}).group,'reported');
  assert.equal(row({lastKind:'failed'}).group,'attention');
  assert.equal(row({lastKind:'canceled'}).group,'attention');
  assert.equal(row({sending:{id:'id',body:'secret'}}).group,'attention');
  assert(!JSON.stringify(row({sending:{id:'id',body:'secret'}})).includes('secret'));
  assert.equal(boardTasks(f.metadata,'other').rows.length,0);
  assert.equal(boardTasks({...f.metadata,'robots.task.bad':{}},'leader').invalid,1);
});
test('Antigravity ACP turns link the exact dispatch and acknowledge the report without user messages',async t=>{
  const {hooks}=fixture(t);
  const lead=addNative('antigravity','Lead','gemini-4-carbon');
  const profile=addNative('antigravity','Reviewer','gemini-4-neon');
  const assignment='robots-dispatch-'+'a'.repeat(64);
  const metadata={'robots.team':{lead},'robots.leaderAgent':'leader','robots.task.test':{
    version:1,leadId:'leader',key:'plan',profile,agentId:'member',updatedAt:'now',
    attempts:{[assignment]:{messageId:assignment,state:'accepted',stage:'send',updatedAt:'now'}},
  }};
  const workspace={id:'w',refresh:async()=>({metadata}),setMetadata:async patch=>Object.assign(metadata,patch)};
  let notice;
  const finish=async (agent,turnId)=>{
    const entries=[{turnId,item:{type:'assistant_message',text:'done'}}];
    const handle={id:agent.id,timeline:{refetch:async()=>({entries})},send:async (_,opts)=>{notice=opts.messageId;}};
    const paseo={workspaces:{ref:()=>workspace},agents:{ref:id=>({...handle,id})}};
    await hooks.get('agent.turn.after')({turnId,outcome:{kind:'completed'},
      agent:{provider:'antigravity',workspaceId:'w',...agent}},{paseo});
  };
  await finish({id:'member',parentAgentId:'leader',metadata:{'robots.member':profile,'robots.taskKey':'plan'}},
    'acp:'+assignment);
  const row=()=>boardTasks(metadata,'leader').rows[0];
  assert.equal(row().group,'reported');
  assert.equal(row().detail,'回报已排队');
  const leader={id:'leader',metadata:{'robots.lead':lead}};
  await finish(leader,'acp:'+notice+'-unrelated');
  assert.equal(row().detail,'回报已排队');
  await finish(leader,'acp:'+notice);
  assert.equal(row().detail,'已回报');
});

test('member receipts prefer the current user message and support providers with only a turn ID',async t=>{
  const {hooks}=fixture(t);
  for (const source of ['clientMessageId','messageId','turnId']) {
    const assignment='robots-dispatch-actual';
    const turnId=source==='turnId' ? assignment : 'provider-turn';
    const entries=[{turnId:'previous',item:{type:'user_message',clientMessageId:'robots-dispatch-old'}},
      {turnId,item:{type:'assistant_message',text:'ok'}}];
    if (source!=='turnId') entries.push({turnId,item:{type:'user_message',[source]:assignment}});
    const metadata={'robots.team':{lead:'LEAD'},'robots.leaderAgent':'leader'};
    const workspace={id:'w',refresh:async()=>({metadata}),setMetadata:async patch=>Object.assign(metadata,patch)};
    const leader={id:'leader',send:async()=>{}};
    const paseo={workspaces:{ref:()=>workspace},agents:{ref:id=>id==='leader'?leader:{timeline:{refetch:async()=>({entries})}}}};
    await hooks.get('agent.turn.after')({turnId,outcome:{kind:'completed'},
      agent:{id:'member',workspaceId:'w',parentAgentId:'leader',provider:'design',
        metadata:{'robots.member':'DESIGN','robots.taskKey':'plan'}}},{paseo});
    const [,report]=Object.entries(metadata).find(([key])=>key.startsWith('robots.report.'));
    assert.equal(report.assignment,assignment);
  }
});

function addNative(engine,name,model='model') {
  const id='robot-native-'+String(native.length+1).padStart(32,'0');
  native.push({engine,provider:engine,name,category:'Game',id,model,systemPrompt:name+' role'});
  return id;
}

test('native leads use their own defaults and share only explicitly selected cross-provider roles',async t=>{
  const {team,hooks}=fixture(t);
  const lead=addNative('claude','Writer'), same=addNative('claude','Editor');
  const other=addNative('pi','Reviewer','anthropic/claude-sonnet');
  const automatic=await team.instructions('claude',lead);
  assert(automatic.includes(same));
  assert(!automatic.includes('Planner') && !automatic.includes(other) && !automatic.includes('Writer role'));
  assert(!(await team.instructions('lead','LEAD')).includes(lead));
  const explicit=await team.instructions('claude',lead,['DESIGN',other]);
  assert(explicit.includes('Planner') && explicit.includes(other) && !explicit.includes(same));
  const {metadata}=await hooks.get('workspace.create.before')({request:{metadata:{'robots.team':{lead,members:['DESIGN',other]}}}});
  const paseo={workspaces:{ref:()=>({refresh:async()=>({metadata})})}};
  const result=await hooks.get('agent.create.before')({request:{workspaceId:'w',
    config:{provider:'codex',model:'old',modeId:'auto-review',thinkingOptionId:'high'}}},{paseo});
  assert.equal(result.config.provider,'claude');
  assert.equal(result.config.model,'model');
  assert.equal(result.config.modeId,undefined);
  assert.equal(result.config.thinkingOptionId,undefined);
  assert.equal(result.config.systemPrompt,'Writer role');
  assert.equal(result.metadata['robots.lead'],lead);
  assert.deepEqual(result.metadata['robots.members'],['DESIGN',other]);
});

test('Antigravity teams keep role models distinct and leave ordinary sessions alone',async t=>{
  const {team,hooks,home}=fixture(t);
  const lead=addNative('antigravity','Lead','gemini-4-neon');
  native[0].thinkingOptionId='xhigh';
  const reviewer=addNative('antigravity','Reviewer','claude-sonnet-5-5');
  const other=addNative('claude','Other','claude-sonnet-5-5');
  const instructions=await team.instructions('antigravity',lead);
  assert(instructions.includes(reviewer) && !instructions.includes(other));
  const metadata={'robots.team':{lead}};
  const paseo={workspaces:{ref:()=>({refresh:async()=>({metadata})})}};
  const create=hooks.get('agent.create.before');
  const result=await create({request:{workspaceId:'w',config:{provider:'codex'}}},{paseo});
  assert.equal(result.config.provider,'antigravity');
  assert.equal(result.config.model,'gemini-4-neon');
  assert.equal(result.config.thinkingOptionId,'xhigh');
  assert.equal(result.config.modeId,undefined);
  assert.equal(result.metadata['robots.lead'],lead);
  const ordinary={config:{provider:'antigravity/claude-sonnet-5-5'}};
  // Ordinary conversations must still open if Robots cannot read its role store.
  fs.writeFileSync(path.join(home,'role-allowlist/policy.json'),'invalid');
  assert.equal(await create({request:ordinary},{paseo:{}}),undefined);
});

test('shared provider health is role-specific and never blocks ordinary sessions',async t=>{
  const {hooks}=fixture(t);
  const one=addNative('pi','Alpha'), two=addNative('pi','Beta');
  native[0].issue='model offline';
  const create=(role,provider='pi')=>hooks.get('agent.create.before')({
    request:{config:{provider},metadata:role ? {'robots.member':role} : {}},
  },{paseo:{}});
  await assert.rejects(create(one),/model offline/);
  assert.equal(await create(two),undefined);
  assert.equal(await create(),undefined);
  await assert.rejects(create(two,'opencode'),/提供方不匹配/);
  await assert.rejects(hooks.get('workspace.create.before')({request:{
    metadata:{'robots.team':{lead:'LEAD',members:[one]}}}}),/model offline/);
});

test('only fixed rosters dispatch to a different provider and keep its full model path',async t=>{
  for (const fixed of [false,true]) {
    const members=fixed ? [] : undefined, f=batch(t,members);
    const id=addNative('opencode','QA','vendor/alpha-1');
    if (fixed) members.push(id);
    await f.run({profile:id,key:'review',task:'Review files'});
    assert.equal(f.calls.length,fixed ? 1 : 0);
    if (!fixed) assert.match(f.notices[0],/不在当前团队/);
    else {
      const request=f.created[0];
      assert.equal(request.config.provider,'opencode/vendor/alpha-1');
      assert.equal(request.config.modeId,undefined);
      assert.match(request.config.systemPrompt,/QA role/);
      assert.equal(request.metadata['robots.member'],id);
    }
  }
});

test('snapshot checks aliases, nested model IDs, unavailable engines, and unsupported thinking',async()=>{
  const {checkNativeProviders}=load('../server/health.ts');
  const roles=[{provider:'claude',model:'opus'},{provider:'pi',model:'vendor/one'},
    {provider:'pi',model:'vendor/one',thinkingOptionId:'high'},{provider:'pi',model:'gone'},
    {provider:'copilot',model:'test'},{provider:'opencode',issue:'disabled'}];
  const entries=[
    {enabled:true,status:'ready',provider:'claude',models:[{id:'opus-1',aliases:['opus']}]},
    {enabled:true,status:'ready',provider:'pi',models:[{id:'vendor/one'}]},
    {enabled:false,status:'ready',provider:'copilot'},
  ];
  await checkNativeProviders({providers:{snapshot:async()=>({entries})}},roles);
  assert.deepEqual(roles.slice(0,2).map(r=>r.issue),[undefined,undefined]);
  assert.match(roles[2].issue,/思考强度/);
  assert.match(roles[3].issue,/未列出模型/);
  assert.match(roles[4].issue,/暂不可用/);
  assert.equal(roles[5].issue,'disabled');
});

test('lead instructions follow the actual guarded roster for every engine',async t=>{
  const {team}=fixture(t);
  const leaders=[['lead','LEAD']];
  for (const engine of ['antigravity','claude','copilot','opencode','pi']) {
    const id=addNative(engine,engine+' lead');
    leaders.push([engine,id]);
  }
  const ordinary=addNative('pi','No guard');
  const guarded=addNative('opencode','Guarded');
  native.at(-1).guardrail={mode:'enforced',writePaths:[],shellCommands:['pwd'],
    allowWebSearch:false,allowSubagents:false,allowMcpTools:[]};
  native.at(-1).notes="short duty";
  for (const [provider,id] of leaders) {
    const empty=await team.instructions(provider,id,[ordinary]);
    assert(!empty.includes('robots-capability-decision'));
    assert(!(await team.instructions(provider,id,[])).includes('robots-capability-decision'));
    const active=await team.instructions(provider,id,[guarded]);
    assert(active.includes('robots-capability-decision') && active.includes('short duty'));
    assert(!active.includes('Guarded role') && !active.includes('核心玩法'));
    assert((await team.instructions(provider,id,['DESIGN'])).includes('robots-capability-decision'));
  }
});

test('enforced native roles pin default for hook-backed engines only',async t=>{
  const {hooks}=fixture(t);
  for (const engine of ['antigravity','claude','copilot','opencode','pi']) {
    const member=addNative(engine,'Guarded '+engine);
    native.at(-1).guardrail={mode:'enforced',writePaths:[],shellCommands:[],
      allowWebSearch:false,allowSubagents:false,allowMcpTools:[]};
    const request={config:{provider:engine,modeId:'unrestricted'},metadata:{'robots.member':member}};
    const value=await hooks.get('agent.create.before')({request},{paseo:{}});
    if (['antigravity','claude'].includes(engine)) assert.equal(value.config.modeId,'default');
    else assert.equal(value,undefined);
    assert.equal(await hooks.get('agent.create.before')({request:{...request,metadata:{}}},{paseo:{}}),undefined);
  }
});

test('English lead instructions and preflight errors use the team language', async t=>{
  const {hooks,team}=fixture(t);
  assert.match(await team.instructions("lead","LEAD",undefined,undefined,"en"), /Available members: .*Planner/);
  health.set("lead",{provider:"lead",ok:false,issue:"技能 例子 来源失效，请核对文件及授权"});
  const request={metadata:{"robots.team":{lead:"LEAD",language:"en"}}};
  await assert.rejects(hooks.get("workspace.create.before")({request}), /Team lead configuration unavailable: Skill 例子/);
});

test('Paseo RPC error envelopes localize their description and preserve diagnostics', ()=>{
  const diagnostic=load('../shared/diagnostics.ts').diagnostic;
  const reason="无法读取或保存角色配置，请检查策略和来源文件（FileNotFoundError）";
  const msg="Request failed: "+reason+" requestType=plugin.rpc.invoke.request code=handler_error";
  assert.equal(diagnostic(msg,"en"),"Could not read or save the role. Check the policy and source files (FileNotFoundError). [plugin.rpc.invoke.request, handler_error]");
  assert.equal(diagnostic(msg,"zh-CN"),reason+" [plugin.rpc.invoke.request, handler_error]");
});
