import {z} from "zod";

const single = z.string().trim().min(1).max(512).refine(s=>!/[\x00-\x1f\x7f]/.test(s));
const pathRule = single.refine(path=>{
  const parts = path.normalize("NFKC").toLowerCase().split("/");
  return !/[\\:\[\]{}~]/.test(path) && !path.includes("..") && !path.includes("**") &&
    !["motion","sdk"].includes(parts[0]) && !/\.(py[co]?|pth|so|dylib|sh|command)$/i.test(path) &&
    parts.every(p=>!!p && !p.startsWith(".") && !["role-allowlist","runtime-grants","antigravity-guards",
      "claude-guards","runtime-skills","node_modules","__pycache__","site-packages","paseo.json","paseo-plugin.json"].includes(p));
}, "仅允许工作区相对路径，禁止 ..、多层通配符和受保护目录");
const commandRule = single.refine(s=>/^(?:\.\/motion (?:status|direct|plan|continuity)|pwd|echo|printf|cat|ls|head|tail|wc)(?: |$)/.test(s)
  && !/[;&|<>`$\\!#~*?{}()\[\]=:]/.test(s) && !s.includes("..") &&
  !/(?:^|[\s"'\/])(?:\/|\.(?!\/motion )|role-allowlist\b|runtime-grants\b|runtime-skills\b|claude-guards\b|antigravity-guards\b)/i.test(s),
  "仅允许单条安全只读命令，禁止拼接、重定向和解释器");
const mcpRule = single.refine(s=>/^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}:(?:\*|[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119})$/.test(s)
  && !s.includes("..") && !/^(?:paseo|robots|codex-role-allowlist|node_repl|shell|terminal|computer_use):/i.test(s), "请用 server:tool 或 server:*，不可授予控制面");
const list = (rule:typeof single)=>z.array(rule).max(64).refine(a=>new Set(a).size===a.length, "范围重复");
export const guardrailSchema = z.object({
  mode:z.enum(["off","enforced"]), writePaths:list(pathRule), shellCommands:list(commandRule),
  allowWebSearch:z.boolean(), allowSubagents:z.boolean(), allowMcpTools:list(mcpRule),
}).strict();
export type NativeGuardrail = z.infer<typeof guardrailSchema>;
export const enforcement = z.enum(["hard-hook","codex-launcher","permission-gate"]);
export function enforcementFor(engine:string) {
  return engine==="codex" ? "codex-launcher" : engine==="claude" || engine==="antigravity" ? "hard-hook" : "permission-gate";
}
export const emptyGuardrail:NativeGuardrail = {
  mode:"off", writePaths:[], shellCommands:[], allowWebSearch:false, allowSubagents:false, allowMcpTools:[],
};
const capability = z.enum(["skills","write_paths","shell_commands","web_search","subagents","mcp_tools"]);
const duration = z.enum(["once","task","session"]);
const reason = z.string().trim().min(1).max(800);
const item = z.object({capability, scope:list(single), duration, reason:reason.optional()}).strict();
export type GrantItem = z.infer<typeof item>;
function validItem({capability:cap,scope}:GrantItem) {
  if (cap==="skills") return scope.length>0 && scope.every(s=>/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$/.test(s) && !s.includes(".."));
  if (cap==="web_search") return scope.every(x=>x.length<=256);
  if (cap==="subagents") return scope.every(x=>["invoke_subagent","define_subagent","swarm","schedule"].includes(x));
  const rule = {write_paths:pathRule,shell_commands:commandRule,mcp_tools:mcpRule}[cap];
  return scope.length>0 && scope.every(x=>rule.safeParse(x).success);
}
export const preGrant = item.refine(validItem, "授权范围无效或触及系统保护项");
const request = item.extend({reason}).strict().refine(validItem, "申请范围无效或触及系统保护项");
export const requests = z.union([request.transform(r=>[r]), z.array(request).min(1).max(3)]);
const requestId = z.string().regex(/^capreq_[0-9a-f]{32}$/);
const decision = z.object({requestId, decision:z.enum(["approve","deny"]), scope:list(single).optional(),
  duration:duration.optional(), note:z.string().max(400).optional()}).strict();
export const decisions = z.union([decision.transform(d=>[d]), z.array(decision).min(1).max(12)]);
export type Decision = z.infer<typeof decision>;
const identity = z.string().regex(/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$/);
const taskId = z.string().regex(/^[a-zA-Z0-9_-]{1,80}$/).nullable();
const binding = {enforcement,engine:z.enum(["antigravity","claude","codex","pi","copilot","opencode"]),agentId:identity,workspaceId:identity,leadId:identity,roleId:identity,taskKey:taskId};
export const requestView = z.object({...binding, requestId, capability, scope:z.array(z.string()), duration,
  reason:z.string(), status:z.enum(["pending","approved","denied"]), turnId:z.string(), assignment:z.string(),
  requestedAt:z.string(), approvedScope:z.array(z.string()).optional(), approvedDuration:duration.optional(),
  note:z.string().optional(), decidedAt:z.string().optional(), decisionTurn:z.string().optional(),
  notified:z.boolean().optional(), delivered:z.boolean().optional()});
export type CapabilityRequest = z.infer<typeof requestView>;
const grantId = z.string().regex(/^grant_[0-9a-f]{32}$/);
const grant = z.object({grantId,requestId:requestId.nullable(),capability,scope:z.array(z.string()),duration,
  taskKey:taskId,grantedBy:identity,grantedAt:z.string(),remainingUses:z.number().int().optional(),
  note:z.string().optional(),revokedAt:z.string().optional(),usedAt:z.string().optional(),endedBy:z.string().optional()});
export const grantView = z.object({...binding,updatedAt:z.string(),grants:z.array(grant),history:z.array(grant).optional()});
export type GrantView = z.infer<typeof grantView>;
export const capabilityAction = z.discriminatedUnion("action",[
  z.object({action:z.literal("revoke"),workspaceId:identity,agentId:identity,grantId}).strict(),
  z.object({action:z.literal("read"),workspaceId:identity,agentId:identity}).strict(),
]);
export type CapabilityAction = z.infer<typeof capabilityAction>;

export function finalBlock(text:string, type:"request"|"decision") {
  // Only act on a complete, standalone final block, never an example in prose.
  const prefix = "```robots-capability-"+type;
  const marker = text.lastIndexOf(prefix);
  if (marker<0 || (marker && text[marker-1]!=="\n")) return;
  const body = text.slice(marker+prefix.length).match(/^[ \t]*\r?\n([\s\S]*?)\r?\n```\s*$/);
  if (!body || body[1].includes("\n```")) return;
  return body[1];
}
