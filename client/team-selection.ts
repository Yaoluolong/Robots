import type { PluginComposer } from "@getpaseo/plugin/client";
import type { EditorState, TeamPair } from "../shared/editor";
import type { Team } from "../shared/team";

// Apply saved defaults only when the user picks a different lead. Catalog
// refreshes, resumed drafts and explicit opt-outs must never rewrite the roster.
export function teamChoices(roles: EditorState["profiles"], lead: string, pairs: TeamPair[]) {
  const role = roles.find(p=>p.id===lead);
  const candidates = roles.filter(p=>p.category===role?.category && p.id!==lead);
  const sameProvider = candidates.filter(p=>p.engine===role?.engine);
  const otherProviders = candidates.filter(p=>p.engine!==role?.engine);
  const available = sameProvider.filter(p=>!p.issue).map(p=>p.id);
  const bindings = pairs.filter(p=>p.lead===lead);
  const defaultGuests = otherProviders.filter(p=>!p.issue && bindings.some(pair=>
    p.id===pair.member && p.provider===pair.provider && p.model===pair.model));
  const unavailable = bindings.filter(pair=>!defaultGuests.some(p=>p.id===pair.member));
  const initial:Team = role && !role.issue && defaultGuests.length
    ? {lead,members:[...available,...defaultGuests.map(p=>p.id)]} : {lead};
  return {role,candidates,sameProvider,otherProviders,available,initial,defaultGuests,unavailable};
}

export type ComposerSelection = {
  provider: string | null;
  model?: string | null;
  thinking?: string | null;
  mode?: string | null;
};

type SyncOptions = {
  read: () => PluginComposer;
  desired: ComposerSelection;
  active: () => boolean;
  refresh: (provider: string) => Promise<unknown>;
  pause?: () => Promise<void>;
};

// Every command belongs to one render's composer. Re-read it after each async change.
export async function syncTeamSelection({read, desired, active, refresh,
  pause = () => new Promise<void>(resolve => setTimeout(resolve, 100))}: SyncOptions) {
  if (!active()) return;
  if (desired.provider && read().agent.provider !== desired.provider) {
    let refreshed = false;
    for (let attempt = 0; active(); attempt++) {
      try {
        await read().setProvider(desired.provider);
        break;
      } catch (error) {
        if (!active()) return;
        if (!String(error).includes("Unknown or unavailable provider:") || attempt >= 99) throw error;
        if (!refreshed) {
          refreshed = true;
          await refresh(desired.provider);
        }
        if (!active()) return;
        await pause();
      }
    }
    // React may publish the new catalog/selection after the setter's promise resolves.
    for (let attempt = 0; active() && read().agent.provider !== desired.provider; attempt++) {
      if (attempt >= 99) throw new Error("负责人设置尚未就绪，请重试");
      await pause();
    }
  }
  for (const field of ["model", "thinking", "mode"] as const) {
    const value = desired[field];
    if (!active()) return;
    if (!value || read().agent[field] === value) continue;
    const composer = read();
    if (field === "model") await composer.setModel(value);
    else if (field === "thinking") await composer.setThinking(value);
    else await composer.setMode(value);
    for (let attempt = 0; active() && read().agent[field] !== value; attempt++) {
      if (attempt >= 99) throw new Error("负责人设置尚未就绪，请重试");
      await pause();
    }
  }
}
