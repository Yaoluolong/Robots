import { defineRpc } from "@getpaseo/plugin";
import { z } from "zod";

export const engines = ["codex","claude","copilot","opencode","pi"] as const;
export type Engine = typeof engines[number];
export const engineNames:Record<Engine,string> = {
  codex:"Codex", claude:"Claude Code", copilot:"GitHub Copilot", opencode:"OpenCode", pi:"Pi",
};
const engine = z.enum(engines).optional();

const id = z.string().regex(/^[a-f0-9]{64}$/);
const grant = z.object({ id, tools: z.array(z.string().min(1).max(256)).max(512).nullable() });
export const fieldsSchema = z.object({
  engine,
  name: z.string().trim().min(1).max(120), category: z.string().trim().min(1).max(80),
  model: z.string().trim().regex(/^[A-Za-z0-9][A-Za-z0-9._:/+@\[\]-]{0,255}$/), systemPrompt: z.string().max(65536),
  thinkingOptionId: z.string().regex(/^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$/).nullable().optional(),
});
export type Fields = z.infer<typeof fieldsSchema>;
const sourceKind = z.enum(["skill", "mcp"]);
const snapshot = z.object({
  revision: id, warnings: z.array(z.string()).optional(),
  profiles: z.array(z.object({
    engine, id: z.string(), name: z.string(), provider: z.string(), category: z.string(), model: z.string(), systemPrompt: z.string(),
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

export const editorRpc = defineRpc({ name: "role.permissions", input: operation, output: snapshot });
export type EditorState = z.infer<typeof snapshot>;
export type EditorAction = z.infer<typeof operation>;
export type Grant = z.infer<typeof grant>;
