import { z } from "zod";

export const nativeEngines = ["claude", "copilot", "opencode", "pi", "antigravity"] as const;

// An omitted roster follows the category. An explicit empty roster permits no delegation.
export const membersSchema = z.array(z.string().min(1)).refine(
  ids => new Set(ids).size === ids.length, "团队成员不能重复",
);
export const teamSchema = z.object({
  language:z.enum(["en","zh-CN"]).optional(),
  lead: z.string().min(1),
  members: membersSchema.optional(),
}).refine(team => !team.members?.includes(team.lead), "负责人不能同时作为成员");
export type Team = z.infer<typeof teamSchema>;
