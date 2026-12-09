import { readFile } from "node:fs/promises";
import { join } from "node:path";

type Profile = { id: string; provider: string };
type HostConfig = { daemon?: { agentProfiles?: Profile[] }; agents?: { providers?: Record<string, { command?: unknown }> } };
type RolePolicy = { version?: number; roles?: Record<string, { profile?: string }> };

export function managedSettingsBindings(home: string, config: HostConfig, policy: RolePolicy) {
  if (policy.version !== 1 || !policy.roles || Array.isArray(policy.roles)) {
    throw new Error("Invalid Robots role policy");
  }
  const profiles = config.daemon?.agentProfiles ?? [];
  const policyPath = join(home, "role-allowlist", "policy.json");
  return Object.entries(policy.roles).flatMap(([provider, role]) => {
    const matches = profiles.filter(p => p.provider === provider || p.id === role?.profile);
    const command = config.agents?.providers?.[provider]?.command;
    if (matches.length !== 1 || matches[0].id !== role?.profile || matches[0].provider !== provider ||
        !Array.isArray(command) || command.length !== 4 || !command.every(v => typeof v === "string") ||
        !command[1].endsWith("/launcher/main.py") || command[2] !== policyPath || command[3] !== provider) return [];
    return [{ profile: matches[0].id, provider }];
  });
}

export async function readSettingsVisibility(home: string) {
  try {
    const [config, policy] = await Promise.all([
      readFile(join(home, "config.json"), "utf8"),
      readFile(join(home, "role-allowlist", "policy.json"), "utf8"),
    ]);
    return { bindings: managedSettingsBindings(home, JSON.parse(config), JSON.parse(policy)) };
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return { bindings: [] };
    throw error;
  }
}
