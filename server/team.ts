import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { z } from "zod";
import type { PluginHookContext, PluginServerContext } from "@getpaseo/plugin/server";
import { diagnostic } from "../shared/diagnostics";
import { nativeEngines, membersSchema, teamSchema, type Team } from "../shared/team";
import {approvalInstructions, approvalInstructionsEn, createCapabilities} from "./capabilities";
import {preGrant, type NativeGuardrail} from "../shared/capabilities";
import {createReportDelivery} from "./reports";
import { checkNativeProviders, readRoleHealth } from "./health";
import { createTaskDispatcher, dispatchError, hasDispatchReceipt } from "./dispatch";

const teamKey = "robots.team";
const leaderKey = "robots.leaderAgent";
const leadTag = "robots.lead";
const memberTag = "robots.member";
const membersTag = "robots.members";
const assignment = z.object({profile:z.string().min(1), key:z.string().regex(/^[a-zA-Z0-9_-]{1,80}$/),
  task:z.string().trim().min(1).max(12000),grants:z.array(preGrant).min(1).max(3).optional()}).strict();

const assignments = z.union([assignment.transform(task => [task]), z.array(assignment).min(1).max(4)]);

type Role = {engine?:string; id:string; name:string; category:string; provider:string; model?:string; modeId?:string;
  thinkingOptionId?:string; systemPrompt?:string; notes?:string; options?:Record<string,unknown>; featureValues?:Record<string,unknown>;
  issue?:string|null; guardrail?:NativeGuardrail};

async function roster(home:string, paseo?:PluginHookContext["paseo"]):Promise<Role[]> {
  const policyFile = join(home, "role-allowlist", "policy.json");
  const config = JSON.parse(await readFile(join(home,"config.json"),"utf8"));
  let policy;
  try { policy=JSON.parse(await readFile(policyFile,"utf8")); }
  catch (error) {
    // A fresh install has no Robots yet. A previously wired launcher must still fail closed.
    const wired=Object.values(config.agents?.providers ?? {}).some(v=>{
      const cmd=(v as {command?:unknown})?.command;
      return Array.isArray(cmd) && cmd.includes(policyFile);
    });
    if ((error as NodeJS.ErrnoException).code==="ENOENT" && !wired) return [];
    throw error;
  }
  const health = await readRoleHealth(home);
  const profiles:Role[] = config.daemon?.agentProfiles ?? [];
  if (paseo) await checkNativeProviders(paseo,health.native);
  const managed = profiles.flatMap(p=>{
    const role = policy.roles[p.provider];
    const cmd = config.agents?.providers?.[p.provider]?.command;
    if (role?.archived === true || role?.profile !== p.id || !Array.isArray(cmd) || cmd.length !== 4 || cmd[2] !== policyFile ||
        cmd[3] !== p.provider || profiles.filter(q=>q.id===p.id || q.provider===p.provider).length!==1) return [];
    const check = health.managed.get(p.provider);
    return [{...p, engine:undefined, issue:check?.ok ? null : check?.issue ?? "角色配置校验未完成",
      category:role.category ?? (p.id.startsWith("gamedev-") ? "游戏开发" : "未分类")}];
  });
  return [...managed,...health.native];
}

function enforced(p:Role|undefined) {
  return !!p && (!p.engine || p.guardrail?.mode==="enforced");
}

function nativeProfile(p:Role) {
  return {provider:p.provider, model:p.model, modeId:enforced(p) && (p.engine==="antigravity" || p.engine==="claude") ? "default" : p.engine ? undefined : p.modeId ?? "auto-review", thinkingOptionId:p.thinkingOptionId,
    systemPrompt:p.systemPrompt, providerOptions:p.options ?? p.featureValues};
}

async function isCodexProvider(home:string, provider:string) {
  if (provider === "codex") return true;
  try {
    const config = JSON.parse(await readFile(join(home, "config.json"), "utf8"));
    return config.agents?.providers?.[provider]?.extends === "codex";
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return false;
    throw error;
  }
}

function eligible(role:Role, lead:Role, members?:string[]) {
  return role.id!==lead.id && role.category===lead.category && (members ? members.includes(role.id) : role.engine===lead.engine);
}

function leadMetadata(team:Team) {
  return {"robots.language":team.language ?? "zh-CN",[leadTag]:team.lead, [membersTag]:team.members ?? null};
}

function leadInstructions(roles:Role[], lead:Role, selected?:string[],language?:unknown) {
  const members = roles.filter(p=>eligible(p,lead,selected) && !p.issue);
  const roster = JSON.stringify(members.map(p=>({id:p.id,name:p.name,responsibility:(p.notes || p.systemPrompt || "").slice(0,400),...(enforced(p)?{guardrail:p.guardrail ?? "codex-launcher"}:{})})));
  if (language === "en") return [
    "You lead this workspace. Agree on goals, deliverables, scope and acceptance criteria with the user. Use the defaults in your role instructions. Ask only if essential information is missing.",
    "Delegate only to the listed members. If none are listed, work alone. Assign implementation, coordinate dependencies and verify their reports against the workspace. Follow up on gaps. Deliver the results and instructions for running them to the user.",
    "To delegate, end your final reply with a separate Markdown code block tagged robots-task. Use a JSON object with profile (the exact member ID), key (a unique English task identifier) and task (the goal, scope, acceptance criteria and what to report). For independent tasks with disjoint files, use a JSON array of up to four objects with unique keys. Wait for reports before assigning dependent work. Follow up with the same key and profile. Choose a new key to change members. After a failed dispatch, check the receipt before retrying. An idle status alone does not justify a retry. Omit the block for normal answers and final delivery.",
    ...(members.some(enforced) ? [approvalInstructionsEn] : []),
    "Available members: " + roster,
  ].join("\n");
  return [
    "你是该工作区的负责人。明确目标、交付物、范围与验收标准。若角色自身提示词已定义默认推进策略，按角色规则执行。仅在缺少关键条件且没有可用默认值时向用户提问。",
    "目标对齐后，只能从下列成员清单中选择成员。清单为空时自行工作，禁止派发。你负责安排具体实施、协调依赖、审查成员汇报，并在工作区核实产物和验收结果。成员完成后你会收到回报；有缺口时继续分工，完成后向用户提供运行方式和交付物。",
    "通过本插件分配工作：在最终回复的末尾单独输出一个以 robots-task 为语言标记的 Markdown 代码块。内容为 JSON 对象，字段 profile 是下列成员的精确 ID，key 为此任务唯一的英文标识，task 是目标、范围、验收条件与需回报的内容。任务独立且修改范围不重叠时，可在同一个代码块中输出最多 4 个这样的对象组成的 JSON 数组，key 不得重复。并行派发后分别跟踪每个 key 的回报，等待所需回报再安排依赖任务，不要重复派发未回报的任务。同一任务续派使用相同 key 和 profile，插件向原成员排队发送新消息；切换成员使用新 key。派发失败时先核对消息是否已被接受，避免仅因界面 idle 重复安排。普通问答和最终交付时不输出此块。",
    ...(members.some(enforced) ? [approvalInstructions] : []),
    "成员清单：" + roster,
  ].join("\n");
}

export function registerTeam(server:PluginServerContext, home:string) {
  const caps=createCapabilities(home);
  const permission=server.addHook("agent.permission.before",async ({agent,request},{paseo})=>{
    // The 0.18 SDK types this event as void. Preserve the decision object
    // for hosts with the newer synchronous permission contract.
    return await caps.permission(paseo,agent,request) as void;
  });
  const closed=server.addHook("agent.close.after",async ({agent},{paseo})=>caps.close(paseo,agent));
  const archived=server.addHook("agent.archive.after",async ({agent},{paseo})=>caps.close(paseo,agent));
  const dispatchTask=createTaskDispatcher();
  const reports=createReportDelivery();
  const before = server.addHook("workspace.create.before", async ({request},context)=>{
    const setting = request.metadata?.[teamKey];
    if (!setting) return;
    const team = teamSchema.parse(setting);
    const roles = await roster(home,context?.paseo);
    const lead = roles.find(p=>p.id===team.lead);
    if (!lead) throw new Error(team.language==="en" ? "The team lead is missing or unbound." : "团队负责人已删除或未绑定");
    if (lead.issue) throw new Error(diagnostic("负责人配置不可用：" + lead.issue, team.language ?? "zh-CN"));
    const memberNames:Record<string,string> = Object.create(null);
    for (const id of team.members ?? []) {
      const member = roles.find(p=>p.id===id && eligible(p,lead,team.members));
      if (!member) throw new Error((team.language==="en" ? "Member unavailable or moved to another category: " : "指定成员不可用或分类已变化：") + id);
      if (member.issue) throw new Error(team.language==="en" ? member.name+" · "+diagnostic(member.issue,"en") : member.name+"配置不可用："+member.issue);
      memberNames[id]=member.name;
    }
    return {...request,metadata:{...request.metadata,[teamKey]:team,
      "robots.memberNames":memberNames, "robots.autoLead":!request.agent && !request.firstAgentContext, [leaderKey]:null}};
  });
  const workspaceCreated = server.addHook("workspace.create.after",async ({workspace},{paseo})=>{
    if (!workspace.metadata[teamKey] || workspace.metadata["robots.autoLead"]!==true) return;
    const team = teamSchema.parse(workspace.metadata[teamKey]);
    const role=(await roster(home,paseo)).find(p=>p.id===team.lead);
    if (!role) throw new Error(team.language==="en" ? "The lead was deleted." : "负责人已删除");
    await paseo.workspaces.ref(workspace.id).agents.create({idempotencyKey:"robots-lead-"+workspace.id,
      title:role.name,config:{provider:role.provider+(role.model?"/"+role.model:"")}, metadata:leadMetadata(team)});
  });
  const agentBefore=server.addHook("agent.create.before",async ({request},{paseo})=>{
    const member = request.metadata?.[memberTag];
    const provider = request.config.provider.split("/")[0];
    const workspace=request.workspaceId && !member
      ? await paseo.workspaces.ref(request.workspaceId).refresh() : undefined;
    const meta=workspace?.metadata;
    const selectingLead = !!meta?.[teamKey] && !meta[leaderKey];
    // Shared providers can also host ordinary sessions. Do not apply Robots'
    // preflight, mode or role prompts to them.
    if (!selectingLead && !member && nativeEngines.some(engine => engine === provider)) return;
    const roles=await roster(home,paseo);
    const configured = roles.find(p=>p.engine ? p.id===member : p.provider===provider);
    if (typeof member==="string" && member.startsWith("robot-native-") &&
        (!configured?.engine || configured.provider!==provider))
      throw new Error(request.metadata?.["robots.language"]==="en" ? "The member is missing or its provider changed." : "原生成员已删除或提供方不匹配");
    if (configured?.issue) throw new Error(request.metadata?.["robots.language"]==="en" ? configured.name+" · "+diagnostic(configured.issue,"en") : configured.name+"配置不可用："+configured.issue);
    if (member && enforced(configured) && (provider==="antigravity" || provider==="claude")) return {...request,config:{...request.config,modeId:"default"}};
    if (!meta?.[teamKey] || meta[leaderKey]) {
      if (request.config.modeId == null && await isCodexProvider(home, request.config.provider)) {
        return {...request, config:{...request.config, modeId:"auto-review"}};
      }
      return;
    }
    const team=teamSchema.parse(meta[teamKey]);
    const role=roles.find(p=>p.id===team.lead);
    if (!role) throw new Error(team.language==="en" ? "The lead was deleted. Select another Robot." : "负责人已删除，请选择其他 Robot");
    if (role.issue) throw new Error(diagnostic("负责人配置不可用：" + role.issue,team.language ?? "zh-CN"));
    const profile = nativeProfile(role);
    if (request.config.provider === profile.provider) {
      if (!role.engine || !enforced(role)) profile.modeId = request.config.modeId ?? profile.modeId;
      profile.model = request.config.model ?? profile.model;
      profile.thinkingOptionId = request.config.thinkingOptionId ?? profile.thinkingOptionId;
    }
    return {...request,config:{cwd:request.config.cwd,...profile,title:role.name},
      metadata:{...request.metadata,...leadMetadata(team)}};
  });
  const agentCreated=server.addHook("agent.create.after",async ({agent},{paseo})=>{
    if (!agent.workspaceId || !agent.metadata[leadTag] || agent.parentAgentId) return;
    const workspace=paseo.workspaces.ref(agent.workspaceId);
    const meta=(await workspace.refresh())?.metadata;
    if (meta?.[teamKey] && teamSchema.parse(meta[teamKey]).lead===agent.metadata[leadTag] && !meta[leaderKey])
      await workspace.setMetadata({[leaderKey]:agent.id});
  });

  const completed=server.addHook("agent.turn.after",async ({agent,turnId,outcome},{paseo})=>{
    if (!agent.workspaceId || !turnId || !(agent.metadata[leadTag] || agent.metadata[memberTag])) return;
    const workspace=paseo.workspaces.ref(agent.workspaceId);
    const meta=(await workspace.refresh())?.metadata;
    if (!meta?.[teamKey] || typeof meta[leaderKey]!=="string") return;
    const leadId=meta[leaderKey];
    const leadHandle=paseo.agents.ref(leadId);
    const roles=await roster(home,paseo);
    const team=teamSchema.parse(meta[teamKey]);
    const lead=roles.find(p=>p.id===team.lead);
    if (!lead) return;
    const isMember=typeof agent.metadata[memberTag]==="string";
    if (isMember ? agent.parentAgentId!==leadId : agent.id!==leadId || agent.provider!==lead.provider) return;
    const memberRole=isMember ? roles.find(p=>p.id===agent.metadata[memberTag] &&
      p.provider===agent.provider && eligible(p,lead,team.members)) : undefined;
    if (!isMember && lead.engine && agent.metadata[leadTag]!==lead.id) return;
    const timeline=paseo.agents.ref(agent.id).timeline;
    let page=await timeline.refetch({direction:"tail",limit:1,wholeTurns:true});
    // Another turn may have started while the after hook was waiting for the host.
    for (let i=0; i<8 && !page.entries.some(e=>e.turnId===turnId) && page.hasOlder && page.startCursor; i++) {
      const cursor=page.startCursor;
      page=await timeline.refetch({direction:"before",cursor,limit:50,wholeTurns:true});
      if (page.reset || page.staleCursor || (page.startCursor && page.startCursor.seq>=cursor.seq)) break;
    }
    const entries=page.entries.filter(e=>e.turnId===turnId);
    const last=entries.map(e=>e.item).filter(i=>i.type==="assistant_message").at(-1);
    const text=last?.type==="assistant_message" ? last.text.trim() : "";
    // Some providers use the original client message ID as their turn ID and
    // expose no user_message in wholeTurns. Never infer a receipt from timing or idle.
    const receipts=new Set<string>([turnId]);
    // Antigravity wraps the original dispatch/report ID in an ACP turn ID.
    // Keep the full turnId for timeline filtering and turn deduplication.
    const acpReceipt=/^acp:(robots-(?:dispatch|report)-[a-f0-9]{64})$/.exec(turnId);
    if (acpReceipt) receipts.add(acpReceipt[1]);
    if (turnId.startsWith("acp:robots-cap-")) receipts.add(turnId.slice(4));
    for (const {item} of entries) {
      if (item.type!=="user_message") continue;
      if (item.messageId) receipts.add(item.messageId);
      if (item.clientMessageId) receipts.add(item.clientMessageId);
    }
    const english=team.language==="en";
    const scope={workspace,leader:leadHandle,language:team.language};
    const access={paseo,workspace,leadId,language:team.language};
    if (isMember) {
      const task=agent.metadata["robots.taskKey"];
      let assignment=[...receipts].reverse().find(id=>id.startsWith("robots-dispatch-"));
      if (!memberRole) {
        // Removing a member during a turn must not discard their already
        // accepted work. Closing the grant store also settles pending requests.
        await caps.close(paseo,agent);
        if (!hasDispatchReceipt(meta,leadId,agent,assignment)) return;
      } else if (enforced(memberRole)) {
        const result=await caps.member(access,agent,turnId,text,receipts,outcome.kind==="completed");
        if (result.handled) return;
        assignment=result.assignment ?? assignment;
      }
      const reason=outcome.kind==="failed" ? dispatchError(outcome.error.message) :
        outcome.kind==="canceled" ? dispatchError(outcome.reason) : "";
      await reports.receive(scope,{memberId:agent.id, profile:String(agent.metadata[memberTag]),
        task:typeof task==="string" && task ? task : agent.id, turnId,outcome,
        assignment,
        text:[text,reason].filter(Boolean).join("\n")});
      return;
    }
    // An unavailable queue or a failed report send must not cancel the leader's own dispatch.
    try { await reports.leaderFinished(scope,meta,receipts); }
    catch (error) { console.error("[Robots] 待发成员回报将在后续回合重试",dispatchError(error)); }
    if (outcome.kind!=="completed") return;
    const notice=(message:string)=>leadHandle.send(message,{activeTurnBehavior:"queue",messageId:`robots-${agent.id}-${turnId}`});
    try {
      const eligibleGrantees=new Set(roles.filter(p=>eligible(p,lead,team.members) && !p.issue && enforced(p)).map(p=>p.id));
      if (await caps.decide(access,turnId,text,eligibleGrantees)) return;
    } catch (error) {
      await notice(english ? "Some decisions failed. Check the requests and scopes. "+diagnostic(dispatchError(error),"en") : "能力审批未全部完成，请核对申请与范围："+dispatchError(error)); return;
    }
    const match=text.match(/(?:^|\n)```robots-task\s*\n([\s\S]*?)\n```\s*$/);
    if (!match) return;
    let tasks;
    try { tasks=assignments.parse(JSON.parse(match[1])); }
    catch { await notice(english ? "Use one robots-task block with one to four tasks. Each needs a profile, key and task, with up to three optional grants." : "任务未派发：请在一个 robots-task 块内提供 1 至 4 个任务，每项含 profile、key、task，可选 grants（最多三项，禁止系统保护项）。"); return; }
    if (new Set(tasks.map(t=>t.key)).size!==tasks.length) {
      await notice(english ? "Nothing dispatched. Task keys must be unique." : "任务未派发：同一批次的 key 不能重复。"); return;
    }
    // Resolve the entire roster before creating any sessions. A send can still fail independently.
    const plan:{task:z.infer<typeof assignment>;member:Role}[]=[];
    for (const task of tasks) {
      const member=roles.find(p=>p.id===task.profile && eligible(p,lead,team.members));
      if (!member || member.issue) {
        await notice(english ? "Nothing dispatched. "+task.key+" · "+(member?.issue ? diagnostic(member.issue,"en") : "Choose an eligible team member.") : "整批任务未派发："+task.key+" 的成员"+(member?.issue ?
          member.name+"配置不可用。"+member.issue : "不在当前团队可用的同分类成员清单中。"));
        return;
      }
      if (task.grants) {
        if (!enforced(member)) {await notice(english ? "Nothing dispatched. Only managed Codex roles and guarded native members support grants." : "整批任务未派发：仅受管 Codex 和启用护栏的原生成员支持 grants。");return;}
        try {await caps.validate(agent.cwd,task.grants,member.engine ?? "codex");}
        catch (error) {await notice(english ? "Nothing dispatched. Invalid grant scope. "+diagnostic(dispatchError(error),"en") : "整批任务未派发：授权范围无效，"+dispatchError(error));return;}
      }
      plan.push({task,member});
    }
    const workspaceId=agent.workspaceId;
    const results=await Promise.allSettled(plan.map(({member,task})=>
      dispatchTask({paseo,workspaceId,leadId,turnId,task,language:team.language,
        prepareGrants:enforced(member) ? (id,assignment,abort)=>
          caps.dispatch(access,id,assignment,task.grants ?? [],abort) : undefined,
        create:{title:member.name+" · "+task.key,
          config:{...nativeProfile(member),provider:member.provider+(member.model?"/"+member.model:""),options:member.options ?? member.featureValues,
            systemPrompt:(member.systemPrompt ?? "")+(english ? "\nImplement the assigned task. Report changes, verification and blockers to the lead." : "\n你是该工作区的实施成员。根据分配的任务实际完成项目工作，汇报修改、验证及阻塞，由负责人汇总。")}}})));
    if (results.some(result=>result.status==="rejected")) {
      const lines=results.map((result,i)=>plan[i].task.key+" · "+plan[i].member.name+
        (result.status==="fulfilled" ? (english ? " · accepted" : "：已接收") : (english ? " · unconfirmed, " : "：未确认，")+diagnostic(dispatchError(result.reason),team.language ?? "zh-CN")));
      await notice([english ? "Some deliveries are unconfirmed. Check receipts before retrying." : "成员任务派发未确认，请逐项核对回执，勿重发已接收的任务。idle 不能说明派发失败。",...lines].join("\n"));
    }
  });
  return {caps,close(){before();workspaceCreated();agentBefore();agentCreated();completed();permission();closed();archived();},
    async instructions(provider:string, profile:unknown, members?:unknown, paseo?:PluginHookContext["paseo"], language?:unknown) {
      const roles=await roster(home,paseo);const lead=roles.find(p=>p.id===profile && p.provider===provider);
      return lead ? leadInstructions(roles,lead,members==null ? undefined : membersSchema.parse(members),language) : undefined;
    }};
}
