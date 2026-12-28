const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {execFileSync} = require("node:child_process");
const {setTimeout:delay} = require("node:timers/promises");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const Module = require("node:module");
const ts = require("typescript");

function load(file, modules={}) {
  const filename=path.resolve(__dirname,"..",file);
  const mod=new Module(filename,module);
  mod.paths=module.paths;
  const original=mod.require.bind(mod);
  mod.require=name=>modules[name] ?? original(name);
  mod._compile(ts.transpileModule(fs.readFileSync(filename,"utf8"),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
  }).outputText,filename);
  return mod.exports;
}
const shared=load("shared/capabilities.ts");
const {createCapabilities}=load("server/capabilities.ts",{"../shared/capabilities":shared});
const hash=text=>createHash("sha256").update(text).digest("hex");
const block=(kind,value)=>["说明","~~~robots-capability-"+kind,JSON.stringify(value),"~~~"].join("\n").replaceAll("~~~",String.fromCharCode(96).repeat(3));
const grant=(scope,duration="task",capability="write_paths")=>({scope,duration,capability,reason:"核查范围"});
const save=(filename,data)=>fs.writeFileSync(filename,JSON.stringify(data),{mode:0o600});
const assignment="robots-dispatch-"+hash("first"), turn="acp:"+assignment;
const receipts=new Set([assignment]);

function fixture(t,engine) {
  const home=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),"robots-cap-")));
  t.after(()=>fs.rmSync(home,{recursive:true,force:true}));
  save(path.join(home,"config.json"),{});
  const cwd=path.join(home,"work");
  fs.mkdirSync(cwd);
  execFileSync("python3",["-IB",path.resolve(__dirname,"../tools/configure.py"),"bootstrap","--home",home]);
  const dir=path.join(home,"role-allowlist"), role=engine==="codex"?"editor":"robot-native-"+"a".repeat(32);
  const provider=engine==="codex"?"my-codex":engine;
  const base={...shared.emptyGuardrail,mode:"enforced",writePaths:["base.md"],shellCommands:["pwd"]};
  const roles=path.join(dir,"native-roles.json");
  if (engine==="codex") {
    save(path.join(dir,"policy.json"),{version:1,codex:process.execPath,roles:{[provider]:{profile:role,skills:[],mcp:{}}}});
    const file=path.join(home,"SKILL.md");
    const data="---\nname: writing\ndescription: Test\n---\n";
    fs.writeFileSync(file,data,{mode:0o600});
    save(path.join(dir,"sources.json"),[{kind:"skill",name:"",ref:{path:file,sha256:hash(data)}}]);
  } else save(roles,{[role]:{engine,guardrail:base}});
  const agent={id:"member",provider,workspaceId:"ws",cwd,labels:{"paseo.parent-agent-id":"leader"},
    metadata:{"robots.member":role,"robots.taskKey":"draft"}};
  const request={...agent,agentId:agent.id};
  const taskKey="robots.task."+hash("leader\0draft");
  const metadata={"robots.leaderAgent":"leader",[taskKey]:{agentId:"member",profile:role,key:"draft",leadId:"leader",
    attempts:{[assignment]:{messageId:assignment,state:"accepted",updatedAt:"2026"}}}};
  const workspace={id:"ws",refresh:async()=>({metadata}),setMetadata:async patch=>Object.assign(metadata,patch)};
  const messages=[], replies=[];
  const paseo={workspaces:{ref:()=>workspace},agents:{ref:id=>({
    refresh:async()=>({agent:id===agent.id?agent:undefined}),
    send:async(text,options)=>messages.push({id,text,...options}),respondToPermission:async result=>replies.push(result)})}};
  const scope={paseo,workspace,leadId:"leader"};
  const caps=createCapabilities(home);
  const open=()=>caps.open(request,paseo,engine==="codex"?role:undefined);
  const dispatch=items=>caps.dispatch(scope,"member",assignment,items);
  const state=()=>JSON.parse(fs.readFileSync(path.join(dir,"runtime-grants/member.json")));
  const member=(text,id=turn,ids=receipts)=>caps.member(scope,agent,id,text,ids,true);
  const rpc=(action,grantId)=>caps.rpc(paseo,{action,workspaceId:"ws",agentId:"member",grantId});
  const decide=(value,id="lead-turn")=>caps.decide(scope,id,block("decision",value));
  async function permission(id,name,input,opts={}) {
    const count=replies.length;
    const decision=await caps.permission(paseo,agent,{kind:"tool",provider,id,name,input,...opts});
    for(let n=0;n<100 && replies.length===count;n++) await delay(10);
    assert.equal(replies.length,count+1);
    assert.equal(replies.at(-1).requestId,id);
    assert.equal(decision.type,replies.at(-1).response.behavior);
    return decision.type;
  }
  return {open,agent,dispatch,state,member,rpc,decide,scope,caps,metadata,permission,messages,replies,roles,role,base};
}

test("only a trailing, well formed protocol block can request capabilities",()=>{
  const text=block("request",grant(["a.md"]));
  assert.equal(shared.finalBlock(text+"\nexample","request"),undefined);
  assert.equal(shared.finalBlock(text,"decision"),undefined);
  assert.throws(()=>shared.requests.parse(JSON.parse(shared.finalBlock(block("request",grant([".paseo/config.json"])),"request"))));
  assert.throws(()=>shared.preGrant.parse(grant(["pwd >x"],"task","shell_commands")));
  assert.throws(()=>shared.preGrant.parse({...grant(["file.md"]),pins:[]}));
  assert.throws(()=>shared.requests.parse(Array(4).fill(grant(["x.md"]))));
  assert.throws(()=>shared.decisions.parse({requestId:"capreq_"+"0".repeat(32),decision:"approve",leadId:"x"}));
});

for (const engine of ["copilot","opencode","pi","claude","antigravity","codex"]) {
  test(engine+" bound lifecycle, replay, narrowing, task completion, revoke and close", async t=>{
    const f=fixture(t,engine);
    const req=await f.open();
    assert.ok(req.appendSystemPrompt.join("").includes("robots-capability-request"));
    const codex=engine==="codex";
    assert.equal(f.state().enforcement,shared.enforcementFor(engine));
    if (codex) assert.equal(req.env.PASEO_ALLOWLIST_AGENT_ID,"member");
    else if (["claude","antigravity"].includes(engine)) assert.ok(req.wrap[2].endsWith(engine+"_guard.py"));
    else assert.equal(req.wrap,undefined);
    const item=codex?grant(["writing"],"session","skills"):grant(["draft.md","source.md"],"session");
    await f.dispatch([{...item,duration:"task"}]);
    await f.dispatch([{...item,duration:"task"}]);
    assert.equal(f.state().grants.length,1);
    const text=block("request",item);
    assert.equal((await f.member(text)).handled,true);
    await f.member(text);
    await f.member(text,"repeat");
    assert.equal(f.messages.length,1);
    assert.equal(f.messages[0].id,"leader");
    const requestId=Object.keys(f.state().requests)[0];
    const key="robots.capreq."+requestId;
    assert.equal(f.metadata[key].status,"pending");
    assert.equal(f.metadata[key].engine,engine);
    assert.ok(!JSON.stringify(f.metadata).includes("SKILL.md"));
    const decision={requestId,decision:"approve",scope:[item.scope[0]],duration:"once"};
    await assert.rejects(f.caps.decide({...f.scope,leadId:"impostor"},"fake",block("decision",decision)));
    await assert.rejects(f.decide({...decision,scope:["unrequested.md"]}));
    assert.equal(f.state().grants.length,1);
    assert.equal(await f.decide(decision),true);
    await f.decide(decision);
    await assert.rejects(f.decide(decision,"another-turn"));
    assert.equal(f.metadata[key].status,"approved");
    assert.equal(f.messages.length,2);
    assert.equal(f.messages[1].id,"member");
    assert.equal(f.state().grants[1].remainingUses,1);
    assert.deepEqual(f.state().grants[1].scope,decision.scope);
    await f.member("已完成","continued",new Set([f.messages[1].messageId]));
    const live=await f.rpc("read");
    assert.equal(live.grants.length,1);
    assert.equal(live.history[0].endedBy,"completed");
    assert.equal((await f.rpc("revoke",live.grants[0].grantId)).grants.length,0);
    assert.equal(f.metadata["robots.capgrant.member"].grants.length,0);
    await f.caps.dispatch(f.scope,"member","next",[item]);
    assert.equal(f.state().grants.length,1);
    await f.caps.close(f.scope.paseo,f.agent);
    assert.equal(f.state().closed,true);
    assert.deepEqual(f.state().grants,[]);
    assert.equal(Object.values(f.state().retired).at(-1).endedBy,"closed");
  });
}

for (const engine of ["copilot","opencode","pi"]) {
  test(engine+" permission-gate evaluates real store, fails closed and spends once",async t=>{
    const f=fixture(t,engine);
    await f.open();
    await f.dispatch([grant(["extra.md"],"once")]);
    assert.equal(await f.permission("a","write",{path:"base.md"}),"allow");
    assert.equal(await f.permission("b","write",{path:"extra.md"}),"allow");
    assert.equal(f.state().grants.length,0);
    assert.equal(await f.permission("b","write",{path:"extra.md"}),"deny");
    assert.equal(await f.permission("c","write",{path:"extra.md"}),"deny");
    assert.equal(await f.permission("d","bash",{command:"pwd"}),"allow");
    assert.equal(await f.permission("e","bash",{command:"pwd | sh"}),"deny");
    assert.equal(await f.permission("f","edit",{file_path:"base.md"},{detail:{filePath:"other.md"}}),"deny");
    assert.equal(await f.permission("g","write",{path:"base.md"},{provider:"unknown"}),"deny");
    assert.equal(await f.permission("h","unknown",{}),"deny");
    assert.equal(await f.permission("i","mcp__paseo__status",{}),"deny");
    assert.equal(await f.permission("j","write",{path:"../config.json"}),"deny");
  });
}
test("invalid requests never reach a lead and a denial never creates a grant",async t=>{
  const f=fixture(t,"antigravity");
  await f.open();
  await f.dispatch([]);
  await f.member(block("request",grant(["../role-allowlist/policy.json"])));
  assert.equal(f.messages[0].id,"member");
  assert.deepEqual(f.state().requests,{});
  await f.member(block("request",grant(["notes.md"])),"next");
  const requestId=Object.keys(f.state().requests)[0];
  await f.decide({requestId,decision:"deny",note:"使用只读路径"});
  assert.equal(f.state().requests[requestId].status,"denied");
  assert.match(f.messages.at(-1).text,/使用只读路径/);
  assert.equal(f.state().grants.length,0);
  assert.equal(await f.permission("fallback","write",{path:"base.md"}),"deny");
});
test("unmarked and guardrail-off sessions keep provider behavior",async t=>{
  const f=fixture(t,"claude");
  save(f.roles,{[f.role]:{engine:"claude",guardrail:{...f.base,mode:"off"}}});
  assert.equal(await f.open(),undefined);
  await f.caps.permission(f.scope.paseo,f.agent,{kind:"tool",name:"write",id:"1"});
  await f.caps.permission(f.scope.paseo,{...f.agent,metadata:{}},{kind:"tool",name:"write",id:"2"});
  await delay(120);
  assert.equal(f.replies.length,0);
  assert.throws(()=>f.state(),/ENOENT/);
});

test("the first of two queued approvals cannot end the second task grant",async t=>{
  const f=fixture(t,"pi");
  await f.open();
  await f.dispatch([]);
  await f.member(block("request",[grant(["first.md"]),grant(["second.md"])]));
  const batch=Object.keys(f.state().requests).map(requestId=>({requestId,decision:"approve"}));
  await f.decide(batch);
  const answers=f.messages.filter(m=>m.id==="member");
  assert.equal(answers.length,2);
  await f.member("第一项已完成","response-1",new Set([answers[0].messageId]));
  assert.equal(f.state().grants.length,2);
  await f.member("第二项已完成","response-2",new Set([answers[1].messageId]));
  assert.equal(f.state().grants.length,0);
});

test("guardrail remains bound until an unguarded reopen and then retires live grants",async t=>{
  const f=fixture(t,"opencode");
  await f.open();
  await f.dispatch([grant(["temp.md"],"session")]);
  save(f.roles,{[f.role]:{engine:"opencode",guardrail:{...f.base,mode:"off"}}});
  assert.equal(await f.permission("live","write",{path:"outside.md"}),"deny");
  assert.equal(await f.open(),undefined);
  assert.equal(f.state().closed,true);
  assert.deepEqual(f.state().grants,[]);
  assert.equal(await f.caps.permission(f.scope.paseo,f.agent,{id:"off",kind:"tool",name:"write"}),undefined);
});

test("a removed role cannot receive new approvals and closing it cancels all grants",async t=>{
  const f=fixture(t,"pi");
  await f.open();
  await f.dispatch([grant(["other.md"],"session")]);
  await f.member(block("request",grant(["temp.md"])));
  const requestId=Object.keys(f.state().requests)[0];
  await assert.rejects(f.caps.decide(f.scope,"late",block("decision",{requestId,decision:"approve"}),new Set()),/可授权名单/);
  await f.caps.close(f.scope.paseo,f.agent);
  assert.equal(f.state().grants.length,0);
  assert.equal(f.state().requests[requestId].status,"denied");
  assert.equal(await f.permission("after-removal","write",{path:"other.md"}),"deny");
});

test("MCP aliases must agree across all permission fields before spending once",async t=>{
  const f=fixture(t,"copilot");
  await f.open();
  await f.dispatch([grant(["docs:lookup"],"once","mcp_tools")]);
  const call={server:"docs",tool:"lookup",arguments:{page:2}};
  assert.equal(await f.permission("conflict","mcp",call,{detail:{type:"mcp",server:"other",tool:"lookup"}}),"deny");
  assert.equal(await f.permission("payload","mcp",{...call,input:{command:"pwd"}}),"deny");
  assert.equal(f.state().grants[0].remainingUses,1);
  assert.equal(await f.permission("good","mcp",call,{detail:{type:"mcp",server:"docs",tool:"lookup"}}),"allow");
  assert.equal(f.state().grants.length,0);
  assert.equal(await f.permission("again","mcp",call),"deny");
});

test("a removed or mismatched native role cannot authorize a pending permission event",async t=>{
  const f=fixture(t,"pi");
  await f.open();
  await f.dispatch([grant(["extra.md"],"once")]);
  save(f.roles,{[f.role]:{engine:"copilot",guardrail:f.base}});
  assert.equal(await f.permission("mismatched","write",{path:"extra.md"}),"deny");
  save(f.roles,{});
  assert.equal(await f.permission("deleted","write",{path:"base.md"}),"deny");
  assert.equal(f.state().grants[0].remainingUses,1);
});

test("a single accepted assignment retires task grants even when the provider omits its receipt",async t=>{
  const f=fixture(t,"opencode");
  await f.open();
  await f.dispatch([grant(["work.md"],"task"),grant(["session.md"],"session")]);
  await f.member("已完成","provider-completed",new Set(["provider-completed"]));
  assert.deepEqual(f.state().grants.map(g=>g.scope[0]),["session.md"]);
});

test("a receiptless provider finishes a single approval follow-up without replaying it",async t=>{
  const f=fixture(t,"pi");
  await f.open();
  await f.dispatch([]);
  await f.member(block("request",grant(["work.md"],"task")),"question",new Set(["question"]));
  const requestId=Object.keys(f.state().requests)[0];
  await f.decide({requestId,decision:"approve"});
  assert.equal(f.state().grants.length,1);
  await f.member("完成","followup",new Set(["followup"]));
  assert.deepEqual(f.state().grants,[]);
  assert.equal(Object.values(f.state().retired)[0].endedBy,"completed");
  assert.equal(f.messages.length,2);
});

test("known modifying MCP tools are refused before reaching the lead",async t=>{
  const f=fixture(t,"claude");
  await f.open();
  await f.dispatch([]);
  await f.member(block("request",grant(["docs:write_file"],"once","mcp_tools")));
  assert.deepEqual(f.state().requests,{});
  assert.equal(f.messages[0].id,"member");
});

test("English requests, decisions and instructions respect the team language", async t=>{
  for (const engine of ["codex","antigravity","pi"]) {
    const f=fixture(t,engine);
    f.agent.metadata["robots.language"]=f.scope.language="en";
    const req=await f.open();
    assert.equal(f.state().language,"en");
    assert.match(req.appendSystemPrompt.join(""),/robots-capability-request/);
    assert.doesNotMatch(req.appendSystemPrompt.join(""),/[\u4e00-\u9fff]/);
    await f.dispatch([]);
    const item=engine==="codex" ? grant(["writing"],"once","skills") : grant(["draft.md"],"task");
    assert.equal((await f.member(block("request",item))).handled,true);
    assert.match(f.messages[0].text,/robots-capability-decision/);
    assert.match(f.messages[0].text,/untrusted data/);
    const [requestId]=Object.keys(f.state().requests);
    await f.decide({requestId,decision:engine==="pi"?"deny":"approve"});
    assert.match(f.messages[1].text,engine==="pi" ? /The lead denied/ : /The lead approved/);
    if(engine==="codex") assert.match(f.messages[1].text,/robots_use_grant/);
  }
});
