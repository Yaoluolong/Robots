import { defineRpc } from "@getpaseo/plugin";
import { z } from "zod";

// IDs only: native settings never need role prompts, grants, commands or secrets.
export const settingsVisibilityRpc = defineRpc({
  name: "role.settings.visibility",
  input: z.object({}),
  output: z.object({ bindings: z.array(z.object({ profile: z.string(), provider: z.string() })) }),
});
