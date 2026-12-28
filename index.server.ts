import { readFile, realpath } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import type { PluginServerContext } from "@getpaseo/plugin/server";

import { nativeEngines } from "./shared/team";
import { runtimeInstaller } from "./server/install";
import { checkNativeProviders } from "./server/health";
import { registerTeam } from "./server/team";
import { capabilityRpc, editorRpc, teamDefaults } from "./shared/editor";
import { editPermissions } from "./server/editor";
import { settingsVisibilityRpc } from "./shared/settings-visibility";
import { readSettingsVisibility } from "./server/settings-visibility";

export default function contribute(server: PluginServerContext) {
  const homePath = process.env.PASEO_HOME || join(homedir(), ".paseo");
  const ensureRuntime = runtimeInstaller(homePath);
  server.registerSettings(teamDefaults);
  server.handle(editorRpc, async (input, context) => {
    await ensureRuntime(context);
    const state = await editPermissions(await realpath(homePath), input);
    await checkNativeProviders(context.paseo, state.profiles.filter(p=>p.state==="native"));
    return state;
  });
  server.handle(settingsVisibilityRpc, async () => readSettingsVisibility(await realpath(homePath)));
  const team = registerTeam(server, homePath);
  server.handle(capabilityRpc,async (input,context)=>{
    await ensureRuntime(context);
    return team.caps.rpc(context.paseo,input);
  });
  const closeOpen = server.addHook("agent.open.before", async ({ request }, context) => {
    if (nativeEngines.some(engine=>engine===request.provider)) {
      const lead=request.metadata?.["robots.lead"],member=request.metadata?.["robots.member"];
      if (!lead && !member) return; // Never touch policy, environment or prompts for ordinary agy.
      await ensureRuntime(context);
      const english = request.metadata?.["robots.language"]==="en";
      const guarded=await team.caps.open(request,context.paseo);
      if (lead && request.purpose!=="history" &&
          (request as {capabilities?:{appendSystemPrompt?:boolean}}).capabilities?.appendSystemPrompt===false)
        throw new Error(english ? "This provider does not support lead instructions." : "此提供方不支持负责人指令，请选择其他负责人");
      if (!lead || request.purpose==="history") return guarded;
      const instructions=await team.instructions(request.provider,lead,request.metadata["robots.members"],context.paseo,request.metadata["robots.language"]);
      if (!instructions) throw new Error(english ? "The lead is missing or its provider changed. Select a new lead." : "原生负责人已删除或提供方不匹配，请重新组建团队");
      const next=guarded ?? request;
      if (next.appendSystemPrompt?.includes(instructions)) return guarded;
      return {...next,appendSystemPrompt:[...(next.appendSystemPrompt ?? []),instructions]};
    }
    const home = await realpath(homePath);
    const policyFile = join(home, "role-allowlist", "policy.json");
    const config = JSON.parse(await readFile(join(home, "config.json"), "utf8"));
    const provider = request.provider;
    const command = config.agents?.providers?.[provider]?.command;
    const wired = Array.isArray(command) && command.includes(policyFile);
    let roles;
    try {
      roles = JSON.parse(await readFile(policyFile, "utf8")).roles;
    } catch {
      if (wired) throw new Error("Cannot read managed role policy " + policyFile);
      return;
    }
    if (!roles || typeof roles !== "object" || Array.isArray(roles)) {
      if (wired) throw new Error("Invalid roles in " + policyFile);
      return;
    }
    if (!wired && !Object.hasOwn(roles, provider)) return;
    if (!wired || command.length !== 4 || command[2] !== policyFile || command[3] !== provider ||
        command[1] !== join(home, "role-allowlist", "bundle", "launcher", "main.py") || !Object.hasOwn(roles, provider)) {
      throw new Error("Invalid allowlist launcher binding for " + provider);
    }
    const profiles = config.daemon.agentProfiles.filter((item: { provider: string; id: string }) =>
      item.provider === provider || item.id === roles[provider].profile);
    if (profiles.length !== 1 || profiles[0].provider !== provider || profiles[0].id !== roles[provider].profile) {
      throw new Error("Ambiguous profile binding for " + provider);
    }
    const wrap: [string, ...string[]] = [command[0], command[1], policyFile, provider, "--bound-command", request.cwd];
    if (request.wrap && (request.wrap.length !== wrap.length || request.wrap.some((arg, i) => arg !== wrap[i]))) {
      throw new Error("Conflicting launch wrap for " + provider);
    }
    await ensureRuntime(context);
    const next = request.metadata?.["robots.member"] && !roles[provider].archived ?
      (await team.caps.open(request,context.paseo,roles[provider].profile)) ?? request : request;
    const instructions = request.metadata?.["robots.lead"] ? await team.instructions(provider,request.metadata["robots.lead"],request.metadata["robots.members"],context.paseo,request.metadata["robots.language"]) : undefined;
    return {
      ...next,
      ...(instructions && !request.appendSystemPrompt?.includes(instructions) ? {appendSystemPrompt:[...(request.appendSystemPrompt ?? []),instructions]} : {}),
      wrap,
      env: {
        ...next.env,
        PASEO_ALLOWLIST_PROVIDER: provider,
        PASEO_ALLOWLIST_CWD: request.cwd,
      },
    };
  });
  return () => { closeOpen(); team.close(); };
}
