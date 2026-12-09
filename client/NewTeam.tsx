import { useEffect, useRef, useState } from "react";
import { TeamRowLayout } from "./web";
import { useQuery } from "@tanstack/react-query";
import { useNewWorkspace, usePaseo, useRpc, type PluginNewWorkspaceItemProps } from "@getpaseo/plugin/client";
import { SettingsAction, SettingsCard, SettingsRow, SettingsSection } from "@getpaseo/plugin/client/ui";
import { editorRpc } from "../shared/editor";
import { useTeamComposer } from "./TeamComposer";
import { RolePicker } from "./RolePicker";
import { syncTeamSelection, type ComposerSelection } from "./team-selection";

export function NewTeam({theme}: PluginNewWorkspaceItemProps) {
  const workspace = useNewWorkspace();
  const paseo = usePaseo();
  const read = useRpc(editorRpc);
  const [error, setError] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [attempt, retry] = useState(0);
  const failed = useRef<string | null>(null);
  const pending = useRef<Promise<void>>(Promise.resolve());
  const query = useQuery({ queryKey:["role-permissions", workspace.host.id], queryFn:() => read({action:"read"}), refetchInterval:10_000 });
  const team = workspace.metadata["robots.team"];
  const lead = team && typeof team === "object" && !Array.isArray(team) ? String(team.lead ?? "") : "";
  const robots = (query.data?.profiles ?? []).filter(p => p.state === "managed");
  const role = robots.find(p => p.id === lead);
  const readComposer = useTeamComposer(workspace.host.id);
  const original = useRef<{host: string; selection: ComposerSelection} | null>(null);
  const provider = role?.provider, model = role?.model, thinking = role?.thinkingOptionId;
  const issue = role?.issue;
  const host = workspace.host.id;
  useEffect(() => paseo.providers.subscribe(update => {
    if (failed.current && update.entries.some(entry => entry.provider === failed.current && entry.status === "ready")) {
      failed.current = null;
      retry(value => value + 1);
    }
  }), [paseo]);
  useEffect(() => {
    if (!readComposer || (lead && !provider)) return;
    if (lead && issue) {setError("负责人配置不可用：" + issue); setSyncing(false); return;}
    let active = true;
    if (original.current?.host !== host) original.current = null;
    failed.current = null;
    setError("");
    setSyncing(true);
    async function sync() {
      if (!active || !readComposer) return;
      const current = readComposer().agent;
      if (lead && !original.current) {
        original.current = {host, selection:{provider:current.provider ?? "codex", model:current.model,
          thinking:current.thinking, mode:current.mode}};
      }
      const desired = lead ? {provider:provider!, model, thinking, mode:"auto-review"} : original.current?.selection;
      if (desired) await syncTeamSelection({read:readComposer, desired, active:() => active,
        refresh:providerId => paseo.providers.refresh({providers:[providerId]})});
      if (active && !lead) original.current = null;
    }
    // Serialize selections so an old async command cannot overwrite a newer choice.
    pending.current = pending.current.catch(() => {}).then(sync).then(() => {
      if (active) {setSyncing(false); setError("");}
    }, issue => {
      if (active) {
        failed.current = provider ?? null;
        setSyncing(false);
        setError("无法同步负责人设置：" + String(issue));
      }
    });
    return () => { active = false; };
  }, [lead, provider, model, thinking, issue, readComposer, host, paseo, attempt]);
  return <SettingsSection title="Robots 团队" testID="robots-team-field">
    <TeamRowLayout />
    <SettingsCard>
    <RolePicker key={host} roles={robots} value={lead} disabled={query.isLoading} colors={theme.colors}
      onSelect={id => {
        if (id === lead) {retry(value => value + 1); return;}
        setError("");
        void workspace.setMetadata({"robots.team":id ? {lead:id} : null}).catch(e=>setError(String(e)));
      }} />
    {lead && <SettingsRow label="把需求写在工作区的第一条消息中" hint="负责人先与你对齐目标，再从同一分类挑选成员。成员在这个工作区实施任务并向负责人汇报。" />}
    {syncing && <SettingsRow label="正在同步负责人设置…" />}
    {(error || query.error) && <SettingsAction label="团队配置" error={error || query.error?.message}
      actionLabel="重试" onPress={() => {void query.refetch(); retry(value => value + 1);}} />}
  </SettingsCard></SettingsSection>;
}
