import { useRobotText } from "./messages";
import { diagnostic } from "../shared/diagnostics";
import { useEffect, useRef, useState } from "react";
import { TeamRowLayout } from "./web";
import { useQuery } from "@tanstack/react-query";
import { useNewWorkspace, usePaseo, useRpc, useSettings, type PluginNewWorkspaceItemProps } from "@getpaseo/plugin/client";
import { SettingsAction, SettingsCard, SettingsRow, SettingsSection, SettingsSwitch, ScrollView } from "@getpaseo/plugin/client/ui";
import { teamSchema, type Team } from "../shared/team";
import { editorRpc, engineNames, teamDefaults } from "../shared/editor";
import { useTeamComposer } from "./TeamComposer";
import { RolePicker } from "./RolePicker";
import { syncTeamSelection, teamChoices, type ComposerSelection } from "./team-selection";

export function NewTeam({theme}: PluginNewWorkspaceItemProps) {
  const {t,locale} = useRobotText();
  const language = locale.startsWith("zh") ? "zh-CN" : "en";
  const workspace = useNewWorkspace();
  const paseo = usePaseo();
  const read = useRpc(editorRpc);
  const defaults = useSettings(teamDefaults);
  const pairs = defaults.status==="ready" ? defaults.values.pairs : [];
  const [error, setError] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [attempt, retry] = useState(0);
  const failed = useRef<string | null>(null);
  const pending = useRef<Promise<void>>(Promise.resolve());
  const query = useQuery({ queryKey:["role-permissions", workspace.host.id], queryFn:() => read({action:"read"}), refetchInterval:10_000 });
  const team = teamSchema.safeParse(workspace.metadata["robots.team"]).data;
  const lead = team?.lead ?? "";
  const members = team?.members;
  useEffect(()=>{
    if (lead && team && language!==team.language)
      void workspace.setMetadata({"robots.team":{...team,language}}).catch(e=>setError(String(e)));
  },[workspace.setMetadata,lead,language,team?.language]);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  async function select(next:Team | null) {
    setSaveError("");
    setSaving(true);
    try { await workspace.setMetadata({"robots.team":next ? {...next,language} : null}); }
    catch (e) { setSaveError(t("saveFailure") + String(e)); }
    finally { setSaving(false); }
  }
  const robots = (query.data?.profiles ?? []).filter(p => p.state === "managed" || p.state === "native");
  const {role,candidates,sameProvider,otherProviders,available,defaultGuests,unavailable} = teamChoices(robots,lead,pairs);
  const included = defaultGuests.filter(p=>members?.includes(p.id)).map(p=>p.name);
  const skipped = unavailable.filter(pair=>!members?.includes(pair.member));
  const guest = !members && otherProviders.length===1 ? otherProviders[0] : undefined;
  const missing = members?.filter(id=>!candidates.some(p=>p.id===id)) ?? [];
  const readComposer = useTeamComposer(workspace.host.id);
  const original = useRef<{host: string; selection: ComposerSelection} | null>(null);
  const provider = role?.provider, model = role?.model, thinking = role?.thinkingOptionId;
  const issue = role?.issue;
  const mode = role?.state==="native" ? undefined : "auto-review";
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
      const desired = lead ? {provider:provider!, model, thinking, mode} : original.current?.selection;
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
  }, [lead, provider, model, thinking, mode, issue, readComposer, host, paseo, attempt]);
  return <SettingsSection title={t("team")} testID="robots-team-field">
    <TeamRowLayout />
    <SettingsCard>
    <RolePicker key={host} roles={robots} value={lead} disabled={query.isLoading || defaults.status==="loading" || saving} colors={theme.colors}
      onSelect={id => {
        if (id === lead) {retry(value => value + 1); return;}
        setError("");
        void select(id ? teamChoices(robots,id,pairs).initial : null);
      }} />
    {(defaults.status==="error" || defaults.status==="invalid") &&
      <SettingsAction label={t("defaultLoadFailed")} error={defaults.error ? diagnostic(defaults.error,locale) : undefined} hint={t("chooseManually")}
        actionLabel={t("retry")} onPress={()=>void defaults.reload()} />}
    {role && <>
      <SettingsSwitch label={t("specify")} testID="robots-fixed-roster" disabled={saving} value={!!members}
        hint={members ? (members.length ? t("fixedHint",{count:members.length}) : t("solo")) :
          t("autoHint",{category:role.category,count:available.length})}
        onValueChange={fixed=>void select(fixed ? {lead,members:available} : {lead})} />
      {!!skipped.length && <SettingsRow label={t("defaultSkipped")}
        hint={t("defaultSkippedHint",{names:skipped.map(pair=>robots.find(p=>p.id===pair.member)?.name ?? t("removedRole")).join(language==="en"?", ":"、")})} />}
      {guest ? <SettingsAction label={t("mixed")} testID="robots-add-guest"
        hint={t("guestHint",{role:[guest.name,engineNames[guest.engine ?? "codex"],guest.model].join(" · ")})}
        actionLabel={t("addGuest")} error={guest.issue ? diagnostic(guest.issue,locale) : undefined} disabled={saving || !!guest.issue || !!issue}
        onPress={()=>void select({lead,members:[...available,guest.id]})} />
        : !!otherProviders.length && <SettingsRow label={t("mixed")}
          hint={[included.length ? t("defaultSelected",{names:included.join(language==="en"?", ":"」「")}) :
            members ? "" : t("selectOthers"),t("exchangeHint")].filter(Boolean).join(language==="en"?" ":"")} />}
      {members && <ScrollView style={{maxHeight:230}} keyboardShouldPersistTaps="handled">
        {[...otherProviders,...sameProvider].map(p=><SettingsSwitch key={p.id} testID={"robots-member-"+p.id}
          label={p.name} hint={[engineNames[p.engine ?? "codex"],p.model,p.thinkingOptionId].filter(Boolean).join(" · ")} error={p.issue ? diagnostic(p.issue,locale) : undefined}
          disabled={saving || (!!p.issue && !members.includes(p.id))} value={members.includes(p.id)}
          onValueChange={checked=>void select({lead,members:checked ? [...members,p.id] : members.filter(id=>id!==p.id)})} />)}
        {missing.map(id=><SettingsAction key={id} label={id} error={t("missingMember")}
          actionLabel={t("removeMember")} disabled={saving} onPress={()=>void select({lead,members:members.filter(item=>item!==id)})} />)}
        {!candidates.length && !missing.length && <SettingsRow label={t("noMembers")} />}
      </ScrollView>}
      <SettingsRow label={t("firstMessage")} hint={t("boardHint")} />
    </>}
    {!!saveError && <SettingsRow label={t("teamConfig")} error={saveError} />}
    {!!lead && !role && query.isSuccess && <SettingsRow label={t("leadGone")} error={t("selectAnother")} />}
    {syncing && <SettingsRow label={t("syncing")} />}
    {(error || query.error) && <SettingsAction label={t("teamConfig")} error={diagnostic(error || query.error?.message || "",locale)}
      actionLabel={t("retry")} onPress={() => {void query.refetch(); retry(value => value + 1);}} />}
  </SettingsCard></SettingsSection>;
}
