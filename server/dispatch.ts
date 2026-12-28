import type {GrantItem} from "../shared/capabilities";
import {createHash} from "node:crypto";
import type {PluginHookContext} from "@getpaseo/plugin/server";
import {z} from "zod";

type PaseoApi=PluginHookContext["paseo"];
type PaseoAgent=NonNullable<ReturnType<ReturnType<PaseoApi["agents"]["ref"]>["current"]>>;
type CreateOptions=Parameters<PaseoApi["agents"]["create"]>[0];

const memberTag = "robots.member";
const taskKey = "robots.taskKey";
const attemptSchema = z.object({turnId:z.string(), messageId:z.string(), taskHash:z.string(),
  state:z.enum(["sending", "accepted", "uncertain"]), stage:z.enum(["create", "send"]),
  error:z.string().optional(), updatedAt:z.string()});
const recordSchema = z.object({version:z.literal(1), leadId:z.string(), key:z.string(), profile:z.string(), agentId:z.string(),
  state:z.enum(["creating", "ready", "uncertain"]), error:z.string().optional(),
  create:z.object({title:z.string(), config:z.object({provider:z.string()}).passthrough()}).optional(),
  attempts:z.record(z.string(),attemptSchema), turns:z.record(z.string(),z.string()), updatedAt:z.string()});

type Input = {paseo:PaseoApi; workspaceId:string; leadId:string; turnId:string; language?:string;
  task:{profile:string; key:string; task:string; grants?:GrantItem[]};
  prepareGrants?:(agentId:string,assignment:string,abort:boolean)=>Promise<void>;
  create:{title:string; config:CreateOptions["config"]}};
const hash = (text:string)=>createHash("sha256").update(text).digest("hex");
const now = ()=>new Date().toISOString();

// Persist actionable codes without copying URLs, credentials or the task prompt into errors.
export function dispatchError(error:unknown) {
  const text=error instanceof Error ? error.message : String(error);
  const source=text.match(/(?:source digest mismatch|cannot read pinned source): [^\r\n]{1,200}/)?.[0];
  if (source) return source;
  return text.replace(/https?:\/\/\S+/g,"[服务地址]")
    .replace(/(?:Bearer\s+|(?:token|secret|password|api[_-]?key)\s*[=:]\s*)[^\s,;]+/gi,"[凭据]").slice(0,400);
}

function bounded<T>(work:Promise<T>, stage:string):Promise<T> {
  let timer:ReturnType<typeof setTimeout>;
  return Promise.race([work,new Promise<never>((_,reject)=>{
    timer=setTimeout(()=>reject(new Error(stage+" timeout; outcome unknown")),10000);
  })]).finally(()=>clearTimeout(timer));
}

function validateMember(agent:PaseoAgent, input:Input) {
  if (agent.workspaceId!==input.workspaceId || agent.labels?.["paseo.parent-agent-id"]!==input.leadId ||
      agent.metadata?.[memberTag]!==input.task.profile ||
      agent.provider!==input.create.config.provider.split("/")[0] || agent.archivedAt) {
    throw new Error("成员会话绑定不匹配或已归档；请检查成员配置，使用新 key 另建任务");
  }
}

async function legacyMember(input:Input) {
  let cursor:string|undefined;
  const matches:PaseoAgent[]=[];
  for (let page=0;page<100;page++) {
    const listed=await input.paseo.agents.list({filter:{includeInternal:true},page:{limit:100,...(cursor?{cursor}:{})}});
    for (const {agent} of listed.entries) {
      if (agent.workspaceId!==input.workspaceId || agent.labels?.["paseo.parent-agent-id"]!==input.leadId ||
          !agent.metadata?.[memberTag] || agent.archivedAt) continue;
      if (agent.metadata[taskKey]===input.task.key || (!agent.metadata[taskKey] && agent.title?.endsWith(" · "+input.task.key)))
        matches.push(agent);
    }
    if (!listed.pageInfo.hasMore) {
      if (matches.length>1) throw new Error("同一任务 key 匹配多个成员会话，请核对后重试");
      if (matches[0]) validateMember(matches[0],input);
      return matches[0];
    }
    if (!listed.pageInfo.nextCursor || listed.pageInfo.nextCursor===cursor) break;
    cursor=listed.pageInfo.nextCursor;
  }
  throw new Error("无法完整核对已有成员任务；未创建或派发，请稍后重试");
}

/** A roster change blocks future work, but not the receipt of a prior assignment. */
export function hasDispatchReceipt(metadata:Readonly<Record<string,unknown>>,leadId:string,
  agent:{id:string;provider:string;metadata:Readonly<Record<string,unknown>>},assignment?:string) {
  const task=agent.metadata[taskKey];
  if (typeof task!=="string" || !assignment) return false;
  const record=recordSchema.safeParse(metadata["robots.task."+hash(leadId+"\0"+task)]).data;
  if (!record || record.agentId!==agent.id || record.leadId!==leadId || record.key!==task ||
      record.profile!==agent.metadata[memberTag] ||
      (record.create && record.create.config.provider.split("/")[0]!==agent.provider)) return false;
  const attempt=record.attempts[assignment];
  return attempt?.messageId===assignment && attempt.stage==="send" &&
    (attempt.state==="accepted" || attempt.state==="sending");
}

export function createTaskDispatcher() {
  const pending=new Map<string,Promise<unknown>>();
  async function dispatch(input:Input) {
    const {paseo,workspaceId,leadId,task,turnId}=input;
    const identity=hash(leadId+"\0"+task.key);
    const recordKey="robots.task."+identity;
    const workspace=paseo.workspaces.ref(workspaceId);
    const saved=(await workspace.refresh())?.metadata?.[recordKey];
    let record:z.infer<typeof recordSchema>;
    if (saved) {
      record=recordSchema.parse(saved);
      if (record.leadId!==leadId || record.key!==task.key || record.profile!==task.profile)
        throw new Error("同一 key 已绑定其他成员 profile，请沿用原成员或使用新 key");
    } else {
      const existing=await legacyMember(input);
      const id=hash("robots-member-v2\0"+leadId+"\0"+task.key);
      record={version:1,leadId,key:task.key,profile:task.profile,
        agentId:existing?.id ?? `${id.slice(0,8)}-${id.slice(8,12)}-5${id.slice(13,16)}-a${id.slice(17,20)}-${id.slice(20,32)}`,
        state:existing?"ready":"creating",attempts:{},turns:{},updatedAt:now(),
        ...(!existing?{create:JSON.parse(JSON.stringify(input.create))}:{})};
    }
    const turnKey=hash(turnId);
    const canonical="robots-dispatch-"+hash(leadId+"\0"+task.key+"\0"+turnId);
    let messageId=record.turns[turnKey] ?? canonical;
    const digest=hash(task.grants?.length ? JSON.stringify([task.task,task.grants]) : task.task);
    const latest=Object.values(record.attempts).at(-1);
    if (!record.turns[turnKey] && !record.attempts[canonical] && latest?.stage==="send" && latest.state!=="accepted") {
      if (latest.taskHash!==digest)
        throw new Error(`上次派发 ${latest.messageId} 结果未确认，请先核对消息是否已被接受；重试须使用原任务内容`);
      messageId=latest.messageId;
    }
    // Keep exceptional retry aliases for the task's lifetime. Dropping an old
    // alias would give a replay a new identity and bypass the host's receipt.
    if (messageId!==canonical) record.turns[turnKey]=messageId;
    if (Object.keys(record.turns).length>4000) throw new Error("任务重试记录已满，请使用新 key 分配后续任务");
    const previous=record.attempts[messageId];
    if (previous && previous.taskHash!==digest) throw new Error("同一派发回合的任务内容已变化，请创建新的负责人回合");
    if (previous?.state==="accepted") return {agentId:record.agentId,messageId,state:"accepted" as const};
    const persist=async()=>{
      record.updatedAt=now();
      await workspace.setMetadata({[recordKey]:JSON.parse(JSON.stringify(record))});
    };
    record.attempts[messageId]={turnId:previous?.turnId ?? turnId,messageId,taskHash:digest,state:"sending",stage:previous?.stage ?? "create",updatedAt:now()};
    // Keep recent diagnostics bounded; older duplicate events still use the host's durable message receipt.
    const attempts=Object.keys(record.attempts);
    for (const id of attempts.slice(0,Math.max(0,attempts.length-50))) delete record.attempts[id];
    await persist();
    let prepared=false, sent=false;
    try {
      let handle=paseo.agents.ref(record.agentId);
      const snapshot=await bounded(handle.refresh(),"member lookup");
      if (snapshot) validateMember(snapshot.agent,input);
      else {
        if (!record.create) throw new Error("原成员会话已缺失，请使用新 key 重新分配任务");
        if (record.create.config.provider.split("/")[0]!==input.create.config.provider.split("/")[0])
          throw new Error("成员 provider 已变更，请使用新 key 分配任务");
        handle=await bounded(workspace.agents.create({...record.create,agentId:record.agentId,
          idempotencyKey:"robots-member-v2-"+identity,parent:paseo.agents.ref(leadId),
          metadata:{[memberTag]:task.profile,[taskKey]:task.key,...(input.language ? {"robots.language":input.language} : {})}}),"member creation");
        if (handle.id!==record.agentId) throw new Error("创建返回的成员会话标识不匹配");
      }
      record.state="ready";delete record.error;
      record.attempts[messageId].stage="send";await persist();
      if (input.prepareGrants) {
        prepared=true;
        await input.prepareGrants(handle.id,messageId,false);
      }
      const prompt = task.grants?.length ? task.task+(input.language==="en" ? "\nThe lead preassigned the following temporary grants. " : "\n主负责人已预分配临时能力：")+JSON.stringify(task.grants) : task.task;
      await bounded(handle.send(prompt,{messageId,activeTurnBehavior:"queue",sourceAgentId:leadId}),"member send");
      sent=true;
      record.attempts[messageId]={...record.attempts[messageId],state:"accepted",updatedAt:now()};
      await persist();
      return {agentId:handle.id,messageId,state:"accepted" as const};
    } catch (error) {
      if (prepared && !sent && input.prepareGrants) {
        // An ambiguous send is not authority to leave new capabilities live.
        await input.prepareGrants(record.agentId,messageId,true);
      }
      const detail=dispatchError(error);
      record.state="uncertain";record.error=detail;
      record.attempts[messageId]={...record.attempts[messageId],state:"uncertain",error:detail,updatedAt:now()};
      await persist();
      throw new Error(`任务 ${task.key}，成员 ${record.agentId.slice(0,7)}，派发 ${messageId}：${detail}`);
    }
  }
  return (input:Input)=>{
    const key=input.workspaceId+"\0"+input.leadId+"\0"+input.task.key;
    const previous=pending.get(key);
    const result=(previous ? previous.catch(()=>undefined) : Promise.resolve()).then(()=>dispatch(input));
    pending.set(key,result);
    void result.finally(()=>{if(pending.get(key)===result)pending.delete(key);}).catch(()=>undefined);
    return result;
  };
}
