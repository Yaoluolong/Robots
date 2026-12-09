import { diagnostic } from "../shared/diagnostics";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { z } from "zod";
import type { PluginServerContext } from "@getpaseo/plugin/server";
import {createReportDelivery} from "./reports";
import { readRoleHealth } from "./health";
import { createTaskDispatcher, dispatchError } from "./dispatch";

const teamKey = "robots.team";
const leaderKey = "robots.leaderAgent";
const leadTag = "robots.lead";
const memberTag = "robots.member";
const teamSchema = z.object({lead:z.string().min(1), language:z.enum(["en","zh-CN"]).optional()});
const assignment = z.object({profile:z.string().min(1), key:z.string().regex(/^[a-zA-Z0-9_-]{1,80}$/),
  task:z.string().trim().min(1).max(12000)}).strict();

type Role = {id:string; name:string; category:string; provider:string; model?:string; modeId?:string;
  thinkingOptionId?:string; systemPrompt?:string; notes?:string; options?:Record<string,unknown>; featureValues?:Record<string,unknown>;
  issue?:string|null};

async function roster(home:string) {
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
  if (policy.roles && !Object.keys(policy.roles).length) return [];
  const health = await readRoleHealth(home);
  const profiles:Role[] = config.daemon?.agentProfiles ?? [];
  return profiles.flatMap(p=>{
    const role = policy.roles[p.provider];
    const cmd = config.agents?.providers?.[p.provider]?.command;
    if (role?.profile !== p.id || !Array.isArray(cmd) || cmd.length !== 4 || cmd[2] !== policyFile ||
        cmd[3] !== p.provider || profiles.filter(q=>q.id===p.id || q.provider===p.provider).length!==1) return [];
    const check = health.get(p.provider);
    return [{...p, issue:check?.ok ? null : check?.issue ?? "角色配置校验未完成",
      category:role.category ?? (p.id.startsWith("gamedev-") ? "游戏开发" : "未分类")}];
  });
}

function nativeProfile(p:Role) {
  return {provider:p.provider, model:p.model, modeId:p.modeId ?? "auto-review", thinkingOptionId:p.thinkingOptionId,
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

function leadInstructions(roles:Role[], lead:Role, language:unknown) {
  const members = roles.filter(p=>p.id!==lead.id && p.category===lead.category && !p.issue);
  const roster = JSON.stringify(members.map(p=>({id:p.id,name:p.name,responsibility:(p.notes || p.systemPrompt || "").slice(0,320)})));
  if (language === "en") return [
    "You lead this workspace. Agree on goals, deliverables, scope and acceptance criteria with the user. For games, clarify the core gameplay, platform and playable scope. Ask and wait for an answer when the scope is unclear.",
    "Choose members from your category, assign implementation, coordinate dependencies and verify their reports against the workspace. Follow up on gaps. Deliver the results and instructions for running them to the user.",
    "To delegate, end your final reply with a separate Markdown code block tagged robots-task. Use a JSON object with profile (the exact member ID), key (a unique English task identifier) and task (the goal, scope, acceptance criteria and what to report). Assign one task at a time and wait for its report before assigning dependent work. Follow up with the same key and profile. Choose a new key to change members. After a failed dispatch, check the receipt before retrying. An idle status alone does not justify a retry. Omit the block for normal answers and final delivery.",
    "Available members: " + roster,
  ].join("\n");
  return [
    "你是该工作区的负责人。先与用户对齐目标、交付物、范围与验收标准。游戏项目应确认核心玩法、目标平台以及可试玩的范围。范围未明确时先提问，等待用户回复。",
    "目标对齐后，你负责选择同分类的成员，安排具体实施、协调依赖、审查成员汇报，并在工作区核实产物和验收结果。成员完成后你会收到回报；有缺口时继续分工，完成后向用户提供运行方式和交付物。",
    "通过本插件分配工作：在最终回复的末尾单独输出一个以 robots-task 为语言标记的 Markdown 代码块。内容为 JSON 对象，字段 profile 是下列成员的精确 ID，key 为此任务唯一的英文标识，task 是目标、范围、验收条件与需回报的内容。每次交付一个任务，等回报再安排依赖它的任务。同一任务续派使用相同 key 和 profile，插件向原成员排队发送新消息；切换成员使用新 key。派发失败时先核对消息是否已被接受，避免仅因界面 idle 重复安排。普通问答和最终交付时不输出此块。",
    "成员清单：" + roster,
  ].join("\n");
}

export function registerTeam(server:PluginServerContext, home:string) {
  const dispatchTask=createTaskDispatcher();
  const reports=createReportDelivery();
  const before = server.addHook("workspace.create.before", async ({request})=>{
    const setting = request.metadata?.[teamKey];
    if (!setting) return;
    const team = teamSchema.parse(setting);
    const lead = (await roster(home)).find(p=>p.id===team.lead);
    if (!lead) throw new Error(team.language === "en" ? "The team lead was deleted or its launcher is unbound." : "团队负责人已删除或未绑定");
    if (lead.issue) throw new Error(diagnostic("负责人配置不可用：" + lead.issue, team.language ?? "zh-CN"));
    return {...request,metadata:{...request.metadata,[teamKey]:team,
      "robots.autoLead":!request.agent && !request.firstAgentContext, [leaderKey]:null}};
  });
  const workspaceCreated = server.addHook("workspace.create.after",async ({workspace},{paseo})=>{
    if (!workspace.metadata[teamKey] || workspace.metadata["robots.autoLead"]!==true) return;
    const {lead,language} = teamSchema.parse(workspace.metadata[teamKey]);
    const role=(await roster(home)).find(p=>p.id===lead);
    if (!role) throw new Error(language === "en" ? "The team lead was deleted." : "负责人已删除");
    await paseo.workspaces.ref(workspace.id).agents.create({idempotencyKey:"robots-lead-"+workspace.id,
      title:role.name,config:{provider:role.provider+(role.model?"/"+role.model:"")}, metadata:{[leadTag]:lead,"robots.language":language ?? "zh-CN"}});
  });
  const agentBefore=server.addHook("agent.create.before",async ({request},{paseo})=>{
    const configured = (await roster(home)).find(p=>p.provider===request.config.provider.split("/")[0]);
    if (configured?.issue) throw new Error(request.metadata?.["robots.language"] === "en"
      ? configured.name + ": " + diagnostic(configured.issue, "en") : configured.name + "配置不可用：" + configured.issue);
    const workspace=request.workspaceId && !request.metadata?.[memberTag]
      ? await paseo.workspaces.ref(request.workspaceId).refresh() : undefined;
    const meta=workspace?.metadata;
    if (!meta?.[teamKey] || meta[leaderKey]) {
      if (request.config.modeId == null && await isCodexProvider(home, request.config.provider)) {
        return {...request, config:{...request.config, modeId:"auto-review"}};
      }
      return;
    }
    const {lead,language}=teamSchema.parse(meta[teamKey]);
    const roles=await roster(home);
    const role=roles.find(p=>p.id===lead);
    if (!role) throw new Error(language === "en" ? "The lead was deleted. Select another Robot." : "负责人已删除，请选择其他 Robot");
    const profile = nativeProfile(role);
    if (request.config.provider === profile.provider) {
      profile.model = request.config.model ?? profile.model;
      profile.thinkingOptionId = request.config.thinkingOptionId ?? profile.thinkingOptionId;
    }
    return {...request,config:{cwd:request.config.cwd,...profile,modeId:request.config.modeId ?? profile.modeId,title:role.name},
      metadata:{...request.metadata,[leadTag]:lead,"robots.language":language ?? "zh-CN"}};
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
    const roles=await roster(home);
    const team = teamSchema.parse(meta[teamKey]);
    const english = team.language === "en";
    const lead=roles.find(p=>p.id===team.lead);
    if (!lead) return;
    const isMember=typeof agent.metadata[memberTag]==="string";
    if (isMember ? agent.parentAgentId!==leadId : agent.id!==leadId || agent.provider!==lead.provider) return;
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
    const receipts=new Set(entries.flatMap(({item})=>item.type==="user_message" && item.clientMessageId ? [item.clientMessageId] : []));
    const scope={workspace,leader:leadHandle,language:team.language};
    if (isMember) {
      const task=agent.metadata["robots.taskKey"];
      const reason=outcome.kind==="failed" ? dispatchError(outcome.error.message) :
        outcome.kind==="canceled" ? dispatchError(outcome.reason) : "";
      await reports.receive(scope,{memberId:agent.id, profile:String(agent.metadata[memberTag]),
        task:typeof task==="string" && task ? task : agent.id, turnId,outcome,
        assignment:[...receipts].reverse().find(id=>id.startsWith("robots-dispatch-")),
        text:[text,reason].filter(Boolean).join("\n")});
      return;
    }
    // An unavailable queue or a failed report send must not cancel the leader's own dispatch.
    try { await reports.leaderFinished(scope,meta,receipts); }
    catch (error) { console.error("[Robots] 待发成员回报将在后续回合重试",dispatchError(error)); }
    if (outcome.kind!=="completed") return;
    const notice=(message:string)=>leadHandle.send(message,{activeTurnBehavior:"queue",messageId:`robots-${agent.id}-${turnId}`});
    const match=text.match(/(?:^|\n)```robots-task\s*\n([\s\S]*?)\n```\s*$/);
    if (!match) return;
    let task;
    try { task=assignment.parse(JSON.parse(match[1])); }
    catch { await notice(english ? "Task not dispatched. Check the profile, key and task fields in robots-task." : "任务未派发：请检查 robots-task 的 profile、key、task 字段。"); return; }
    const member=roles.find(p=>p.id===task.profile && p.id!==lead.id && p.category===lead.category);
    if (!member) { await notice(english ? "Choose a member from the lead’s category. The member must exist and be different from the lead." : "任务未派发：成员已删除、不是同一分类或为负责人自己。请重新选择。"); return; }
    if (member.issue) { await notice(english ? "Task not dispatched. " + member.name + ": " + diagnostic(member.issue, "en") : "任务未派发：" + member.name + "配置不可用。" + member.issue); return; }
    try {
      await dispatchTask({paseo,workspaceId:agent.workspaceId,leadId,turnId,task,language:team.language,
        create:{title:member.name+" · "+task.key,
          config:{...nativeProfile(member),provider:member.provider+(member.model?"/"+member.model:""),options:member.options ?? member.featureValues,
            systemPrompt:(member.systemPrompt ?? "")+(english ? "\nYou implement the assigned task in this workspace. Report changes, verification and blockers to the team lead." : "\n你是该工作区的实施成员。根据分配的任务实际完成项目工作，汇报修改、验证及阻塞，由负责人汇总。")}}});
    } catch (error) {
      const detail=dispatchError(error);
      console.error("[Robots] 任务派发失败："+detail);
      await notice(english ? "Delivery to " + member.name + " is unconfirmed. " + diagnostic(detail, "en") + " Check the message receipt before retrying. An idle status can mean the previous turn finished." : "成员任务派发未确认："+member.name+"。"+detail+"。请先核对该派发消息是否已被接受；idle 也可能表示上一回合已完成。不要仅因状态 idle 反复重试。");
    }
  });
  return {close(){before();workspaceCreated();agentBefore();agentCreated();completed();},
    async instructions(provider:string, profile:unknown, language?:unknown) {
      const roles=await roster(home);const lead=roles.find(p=>p.id===profile && p.provider===provider);
      return lead ? leadInstructions(roles,lead,language) : undefined;
    }};
}
