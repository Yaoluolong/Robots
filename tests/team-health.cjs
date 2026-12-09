const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const filename = path.resolve(__dirname, '../server/team.ts');
const mod = new Module(filename, module); mod.filename=filename; mod.paths=module.paths;
let health = new Map();
const normalRequire = mod.require.bind(mod);
const dispatchFile = path.resolve(__dirname,'../server/dispatch.ts');
const dispatchMod = new Module(dispatchFile,module);dispatchMod.filename=dispatchFile;dispatchMod.paths=module.paths;
dispatchMod._compile(ts.transpileModule(fs.readFileSync(dispatchFile,'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText,dispatchFile);
const reportsFile=path.resolve(__dirname,'../server/reports.ts');
const reportsMod=new Module(reportsFile,module);reportsMod.filename=reportsFile;reportsMod.paths=module.paths;
reportsMod._compile(ts.transpileModule(fs.readFileSync(reportsFile,'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText,reportsFile);
const diagnosticsFile=path.resolve(__dirname,'../shared/diagnostics.ts');
const diagnosticsMod=new Module(diagnosticsFile,module);
diagnosticsMod._compile(ts.transpileModule(fs.readFileSync(diagnosticsFile,'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText,diagnosticsFile);
mod.require = name => name==='../shared/diagnostics' ? diagnosticsMod.exports : name==='./reports' ? reportsMod.exports : name === './health' ? {readRoleHealth:async () => health}
  : name === './dispatch' ? dispatchMod.exports : normalRequire(name);
mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText, filename);
const { registerTeam } = mod.exports;

function fixture(t) {
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'robots-team-health-'));
  t.after(()=>fs.rmSync(home,{recursive:true,force:true}));
  fs.mkdirSync(path.join(home,'role-allowlist'));
  const file=path.join(home,'role-allowlist/policy.json');
  const profiles=[{id:'LEAD',provider:'lead',name:'Leader',model:'test'},
    {id:'DESIGN',provider:'design',name:'Planner',model:'test'}];
  const policy={roles:Object.fromEntries(profiles.map(p=>[p.provider,{profile:p.id,category:'Game'}]))};
  const config={daemon:{agentProfiles:profiles},agents:{providers:Object.fromEntries(profiles.map(p=>[
    p.provider,{command:['/python','/bundle/launcher/main.py',file,p.provider]}]))}};
  fs.writeFileSync(file,JSON.stringify(policy));
  fs.writeFileSync(path.join(home,'config.json'),JSON.stringify(config));
  health = new Map(profiles.map(p=>[p.provider,{provider:p.provider,ok:true,issue:null}]));
  const hooks=new Map();
  const team=registerTeam({addHook:(name,handler)=>{hooks.set(name,handler);return()=>{};}},home);
  return {hooks,team};
}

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


test('English lead instructions and preflight errors use the team language', async t=>{
  const {hooks,team}=fixture(t);
  assert.match(await team.instructions("lead","LEAD","en"), /Available members: .*Planner/);
  health.set("lead",{provider:"lead",ok:false,issue:"技能 例子 来源失效，请核对文件及授权"});
  const request={metadata:{"robots.team":{lead:"LEAD",language:"en"}}};
  await assert.rejects(hooks.get("workspace.create.before")({request}), /Team lead configuration unavailable: Skill 例子/);
});

test('Paseo RPC error envelopes localize their description and preserve diagnostics', ()=>{
  const diagnostic=diagnosticsMod.exports.diagnostic;
  const reason="无法读取或保存角色配置，请检查策略和来源文件（FileNotFoundError）";
  const msg="Request failed: "+reason+" requestType=plugin.rpc.invoke.request code=handler_error";
  assert.equal(diagnostic(msg,"en"),"Could not read or save the role. Check the policy and source files (FileNotFoundError). [plugin.rpc.invoke.request, handler_error]");
  assert.equal(diagnostic(msg,"zh-CN"),reason+" [plugin.rpc.invoke.request, handler_error]");
});
