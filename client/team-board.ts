import { z } from "zod";

// Only project routing and status fields. Prompts, launch settings and report bodies stay out of the UI.
const taskSchema = z.object({
  version:z.literal(1), leadId:z.string(), key:z.string(), profile:z.string(), agentId:z.string(),
  updatedAt:z.string(), attempts:z.record(z.string(),z.object({
    messageId:z.string(), updatedAt:z.string(), state:z.enum(["sending","accepted","uncertain"]),
    stage:z.enum(["create","send"]),
  })),
});
const reportSchema = z.object({
  leadId:z.string(), memberId:z.string(), profile:z.string(), task:z.string(), assignment:z.string(),
  lastKind:z.enum(["completed","failed","canceled"]).nullable(), count:z.number(),
  sending:z.object({id:z.string()}).nullable(), awaiting:z.string().nullable(),
});

export type TaskGroup = "attention" | "waiting" | "reported";
export type TaskRow = {
  key:string; profile:string; agentId:string; updatedAt:string;
  group:TaskGroup; label:string; detail:string;
};

export function boardTasks(metadata:Readonly<Record<string,unknown>>, leadId:string) {
  const reports = new Map<string,z.infer<typeof reportSchema>>();
  const tasks:z.infer<typeof taskSchema>[] = [];
  let invalid = 0;
  for (const [key,value] of Object.entries(metadata)) {
    if (key.startsWith("robots.report.")) {
      const report = reportSchema.safeParse(value);
      if (!report.success) { invalid++; continue; }
      if (report.data.leadId===leadId) reports.set(report.data.memberId,report.data);
    } else if (key.startsWith("robots.task.")) {
      const task = taskSchema.safeParse(value);
      if (!task.success) { invalid++; continue; }
      if (task.data.leadId===leadId) tasks.push(task.data);
    }
  }
  const rows:TaskRow[] = [];
  for (const task of tasks) {
    const {key,profile,agentId,updatedAt} = task;
    const attempt = Object.values(task.attempts).sort((a,b)=>a.updatedAt.localeCompare(b.updatedAt)).at(-1);
    if (!attempt) { invalid++; continue; }
    const report = reports.get(agentId);
    const current = report?.profile===profile && report.task===key && report.assignment===attempt.messageId
      ? report : undefined;
    const row:TaskRow = {key,profile,agentId,updatedAt,group:"waiting",label:"已接收，待回报",detail:""};
    if (current?.lastKind) {
      row.label = {completed:"回合完成",failed:"执行失败",canceled:"已取消"}[current.lastKind];
      row.group = current.lastKind==="completed" && !current.sending ? "reported" : "attention";
      row.detail = current.sending ? "回报发送待确认" : current.count ? "待合并 "+current.count+" 条更新" :
        current.awaiting ? "回报已排队" : "已回报";
    } else if (attempt.state==="uncertain") {
      row.group = "attention";
      row.label = attempt.stage==="create" ? "创建未确认" : "派发未确认";
      row.detail = "请先核对成员会话，避免重复派发";
    } else if (attempt.state==="sending") {
      row.label = attempt.stage==="create" ? "正在创建" : "正在派发";
    }
    rows.push(row);
  }
  return {rows:rows.sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt)), invalid};
}
