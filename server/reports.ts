import {createHash} from "node:crypto";
import type {PluginHookContext, PluginTurnOutcome} from "@getpaseo/plugin/server";
import {z} from "zod";

type Api = PluginHookContext["paseo"];
type Workspace = ReturnType<Api["workspaces"]["ref"]>;
type Leader = ReturnType<Api["agents"]["ref"]>;
const prefix = "robots.report.";
const hash = (s:string)=>createHash("sha256").update(s).digest("hex");
const kind = z.enum(["completed","failed","canceled"]);
const entry = z.object({kind, text:z.string(), turnId:z.string()});
const record = z.object({
  leadId:z.string(), memberId:z.string(), profile:z.string(), task:z.string(),
  assignment:z.string(), seen:z.array(z.string()), turns:z.array(z.string()), lastKind:kind.nullable(),
  pending:z.array(entry), count:z.number().int().nonnegative(),
  sending:z.object({id:z.string(), body:z.string()}).nullable(), awaiting:z.string().nullable(),
});
type RecordState = z.infer<typeof record>;
const labels = {completed:"回合完成", failed:"执行失败", canceled:"执行已取消"};

const englishLabels = {completed:"Turn completed", failed:"Execution failed", canceled:"Execution canceled"};

function body(s:RecordState, language?:string) {
  const english = language === "en";
  const status = english ? englishLabels : labels;
  const budget = Math.floor(10000 / s.pending.length);
  const parts = s.pending.map(e=>status[e.kind]+"\n"+(e.text.length>budget?"…"+e.text.slice(-budget):e.text));
  const heading = s.count===1 ? status[s.pending[0].kind] : english ? s.count+" updates combined" : "合并 "+s.count+" 次更新";
  const omitted = s.count>s.pending.length ? (english ? "\nEarlier updates are available in the member’s chat." : "\n较早的更新可在成员会话中查看。") : "";
  return (english ? `Member report (${s.profile}, ${heading})\nTask ${s.task}\n` : `成员任务回报（${s.profile}，${heading}）\n任务 ${s.task}\n`) +
    (s.count===1 ? s.pending[0].text : parts.join("\n\n")) + omitted;
}

type Scope = {workspace:Workspace; leader:Leader; language?:string};
type Update = {memberId:string; profile:string; task:string; turnId:string; assignment?:string;
  text:string; outcome:PluginTurnOutcome};

// Queue receipts and buffered updates survive plugin reload. Never edit a queued user message.
export function createReportDelivery() {
  const locks = new Map<string,Promise<void>>();
  function serial(id:string, work:()=>Promise<void>) {
    const next = (locks.get(id) ?? Promise.resolve()).catch(()=>{}).then(work);
    locks.set(id,next);
    return next.finally(()=>{if (locks.get(id)===next) locks.delete(id);});
  }
  async function save(scope:Scope, key:string, s:RecordState) {
    await scope.workspace.setMetadata({[key]:s});
  }
  async function deliver(scope:Scope, key:string, s:RecordState) {
    if (s.awaiting || (!s.pending.length && !s.sending)) return;
    if (!s.sending) {
      const last = s.pending.at(-1)!;
      s.sending={id:"robots-report-"+hash(key+"\0"+last.turnId), body:body(s,scope.language)};
      s.pending=[]; s.count=0;
      await save(scope,key,s);
    }
    // If a send/ack is lost, resend the exact persisted envelope with the original receipt ID.
    await scope.leader.send(s.sending.body,{activeTurnBehavior:"queue",messageId:s.sending.id});
    s.awaiting=s.sending.id; s.sending=null;
    await save(scope,key,s);
  }
  async function receive(scope:Scope, u:Update) {
    const key=prefix+hash(JSON.stringify([scope.leader.id,u.memberId,u.task]));
    await serial(scope.workspace.id+key,async()=>{
      const raw=(await scope.workspace.refresh())?.metadata?.[key];
      const s:RecordState=raw==null ? {leadId:scope.leader.id, memberId:u.memberId, task:u.task, profile:u.profile,
        assignment:"",seen:[],turns:[],lastKind:null,pending:[],count:0,sending:null,awaiting:null} : record.parse(raw);
      if (s.leadId!==scope.leader.id || s.memberId!==u.memberId || s.profile!==u.profile || s.task!==u.task)
        throw new Error("成员回报的任务绑定已变化");
      const status=u.outcome.kind;
      const detail=status==="completed" ? "" : u.outcome.kind==="failed" ? u.outcome.error.code || "" : "";
      const text=[u.text.trim(),detail].filter(Boolean).join("\n").replace(/\r\n/g,"\n");
      if (!s.turns.includes(u.turnId)) {
        if (u.assignment && u.assignment!==s.assignment) {s.assignment=u.assignment;s.seen=[];s.lastKind=null;}
        if (s.lastKind!==status && (text || status!=="completed")) s.seen=[];
        const fingerprint=hash(status+"\0"+text);
        if ((text || status!=="completed") && !s.seen.includes(fingerprint)) {
          s.pending.push({turnId:u.turnId,kind:status,text:text.slice(-10000) || (scope.language === "en" ? englishLabels : labels)[status]});
          // Keep recent detail and the latest failure/cancellation while bounding workspace metadata.
          if (s.pending.length>6) {
            const drop=s.pending.findIndex((e,i)=>i<s.pending.length-1 &&
              (e.kind==="completed" || s.pending.slice(i+1).some(later=>later.kind===e.kind)));
            s.pending.splice(drop,1);
          }
          s.count++;
          s.seen=[...s.seen.slice(-127),fingerprint];
          s.lastKind=status;
        }
        s.turns=[...s.turns.slice(-127),u.turnId];
        await save(scope,key,s);
      }
      await deliver(scope,key,s);
    });
  }
  async function leaderFinished(scope:Scope, metadata:Record<string,unknown>, receipts:Set<string>) {
    // Newer hosts expose a read-only queue listing. It also detects a manually withdrawn
    // notice. Older hosts acknowledge via the message IDs on the leader's actual timeline.
    let queued:Promise<Set<string>>|undefined;
    const queue=(scope.leader as Leader & {queue?:{list():Promise<{items:{id:string}[]}>}}).queue;
    const tasks=Object.entries(metadata).filter(([key,raw])=>key.startsWith(prefix) && raw && typeof raw==="object" &&
      "leadId" in raw && raw.leadId===scope.leader.id && (("awaiting" in raw && raw.awaiting) ||
      ("sending" in raw && raw.sending) || ("count" in raw && raw.count)));
    await Promise.all(tasks.map(([key])=>serial(scope.workspace.id+key,async()=>{
      const s=record.parse((await scope.workspace.refresh())?.metadata?.[key]);
      if (s.sending && receipts.has(s.sending.id)) {
        // The leader processed the envelope even though the sender did not receive its ack.
        s.sending=null;
        await save(scope,key,s);
      }
      if (s.awaiting) {
        if (!receipts.has(s.awaiting)) {
          if (!queue) return;
          queued ??= queue.list().then(result=>new Set(result.items.map(item=>item.id)));
          if ((await queued).has(s.awaiting)) return;
        }
        s.awaiting=null;
        await save(scope,key,s);
      }
      await deliver(scope,key,s);
    })));
  }
  return {receive,leaderFinished};
}
