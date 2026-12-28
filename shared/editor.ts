import { defineRpc, defineSettings } from "@getpaseo/plugin";
import { z } from "zod";
import { capabilityAction, grantView, guardrailSchema } from "./capabilities";
import { nativeEngines } from "./team";

export const engines = ["codex", ...nativeEngines] as const;
export type Engine = typeof engines[number];
export const engineNames:Record<Engine,string> = {
  codex:"Codex", claude:"Claude Code", copilot:"GitHub Copilot", opencode:"OpenCode", pi:"Pi", antigravity:"Antigravity",
};
const engine = z.enum(engines).optional();

// Scope defaults to the host that owns these role IDs. A new host starts with none.
const pair = z.object({
  lead: z.string().min(1).max(200), member: z.string().min(1).max(200),
  provider: z.string().min(1), model: z.string().min(1),
}).refine(p => p.lead !== p.member, "默认成员不能是负责人本人");
export type TeamPair = z.infer<typeof pair>;
export const teamDefaults = defineSettings({
  id: "team-defaults", scope: "host", version: 1,
  schema: z.object({
    pairs: z.array(pair).refine(rows => new Set(rows.map(p=>JSON.stringify([p.lead,p.member]))).size === rows.length,
      "同一负责人的默认成员不能重复").default([]),
  }),
});

const id = z.string().regex(/^[a-f0-9]{64}$/);
const grant = z.object({ id, tools: z.array(z.string().min(1).max(256)).max(512).nullable() });
export const fieldsSchema = z.object({
  engine, notes:z.string().max(400).optional(), guardrail:guardrailSchema.optional(),
  name: z.string().trim().min(1).max(120), category: z.string().trim().min(1).max(80),
  model: z.string().trim().regex(/^[A-Za-z0-9][A-Za-z0-9._:/+@\[\]-]{0,255}$/), systemPrompt: z.string().max(65536),
  thinkingOptionId: z.string().regex(/^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$/).nullable().optional(),
}).refine(f=>f.guardrail===undefined || !!f.engine && f.engine!=="codex", "仅原生角色支持此护栏配置")
  .refine(f=>f.notes===undefined || !!f.engine && f.engine!=="codex", "仅原生角色支持独立职责摘要");
export type Fields = z.infer<typeof fieldsSchema>;
const sourceKind = z.enum(["skill", "mcp"]);
const snapshot = z.object({
  revision: id, warnings: z.array(z.string()).optional(),
  profiles: z.array(z.object({
    engine, notes:z.string().max(400).optional(), guardrail:guardrailSchema.optional(), id: z.string(), name: z.string(), provider: z.string(), category: z.string(), model: z.string(), systemPrompt: z.string(),
    thinkingOptionId: z.string().optional(), state: z.enum(["managed", "native", "unbound", "unmanaged"]), grants: z.array(grant),
    issue: z.string().nullable().optional(),
  })),
  options: z.array(z.object({
    id, kind: sourceKind, name: z.string(), description: z.string().optional(), origin: z.string().optional(), path: z.string(), digest: id,
    tools: z.array(z.string()), error: z.string().nullable(),
  })),
});
const operation = z.discriminatedUnion("action", [
  z.object({ action: z.literal("read") }),
  z.object({ action: z.literal("save"), revision: id, profile: z.string().max(200), grants: z.array(grant).max(2048) }),
  z.object({ action: z.literal("create"), revision: id, fields: fieldsSchema, grants: z.array(grant).max(2048) }),
  z.object({ action: z.literal("update"), revision: id, profile: z.string(), fields: fieldsSchema, grants: z.array(grant).max(2048) }),
  z.object({ action: z.literal("delete"), revision: id, profile: z.string() }),
  z.object({ action: z.literal("register"), revision: id, kind: sourceKind, path: z.string().min(1).max(4096),
    name: z.string().max(200) }),
]);

export const capabilityRpc = defineRpc({name:"robots.capabilities",input:capabilityAction,output:grantView});
export const editorRpc = defineRpc({ name: "role.permissions", input: operation, output: snapshot });
export type EditorState = z.infer<typeof snapshot>;
export type EditorAction = z.infer<typeof operation>;
export type Grant = z.infer<typeof grant>;
