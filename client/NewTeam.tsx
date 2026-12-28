import { useRobotText } from "./messages";
import { diagnostic } from "../shared/diagnostics";
import { useEffect, useRef, useState } from "react";
import { TeamRowLayout } from "./web";
import { useQuery } from "@tanstack/react-query";
import { View } from "react-native";
import { useNewWorkspace, usePaseo, useRpc, useSettings, type PluginNewWorkspaceItemProps } from "@getpaseo/plugin/client";
import { Modal, SettingsAction, SettingsCard, SettingsRow, SettingsSection, SettingsSwitch } from "@getpaseo/plugin/client/ui";
import { teamSchema, type Team } from "../shared/team";
import { editorRpc, engineNames, teamDefaults } from "../shared/editor";
import { useTeamComposer } from "./TeamComposer";
import { RolePicker } from "./RolePicker";
import { syncTeamSelection, teamChoices, type ComposerSelection } from "./team-selection";

export function NewTeam({theme, layout}: PluginNewWorkspaceItemProps) {
  const compact = layout.compact;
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
  const [rosterOpen, setRosterOpen] = useState(false);
  async function select(next:Team | null) {
    setSaveError("");
    setSaving(true);
    try { await workspace.setMetadata({"robots.team":next ? {...next,language} : null}); }
    catch (e) { setSaveError(t("saveFailure") + String(e)); }
    finally { setSaving(false); }
  }
  const robots = (query.data?.profiles ?? []).filter(p => p.state === "managed" || p.state === "native");
  const {role,candidates,sameProvider,otherProviders,available,initial,defaultGuests,unavailable} = teamChoices(robots,lead,pairs);
  const guest = !members && otherProviders.length===1 ? otherProviders[0] : undefined;
  const missing = members?.filter(id=>!candidates.some(p=>p.id===id)) ?? [];
  const rosterHint = members ? (members.length ? t("fixedHint",{count:members.length}) : t("solo")) :
    role ? t("autoHint",{category:role.category,count:available.length}) : undefined;
  const crossProvider = otherProviders.some(p=>members?.includes(p.id));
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
  const rolePicker = <RolePicker key={host} roles={robots} value={lead} disabled={query.isLoading || saving}
    colors={theme.colors} inline={compact} onSelect={id => {
      if (id === lead) {retry(value => value + 1); return;}
      setError("");
      void select(id ? teamChoices(robots,id,pairs).initial : null);
    }} />;
  const saveFailure = !!saveError && <SettingsRow label={t("teamConfig")} error={saveError} />;
  const statusRows = <>
    {!!lead && !role && query.isSuccess && <SettingsRow label={t("leadGone")} error={t("selectAnother")} />}
    {syncing && <SettingsRow label={t("syncing")} />}
    {(error || query.error) && <SettingsAction label={t("teamConfig")} error={diagnostic(error || query.error?.message || "",locale)}
      actionLabel={t("retry")} onPress={() => {void query.refetch(); retry(value => value + 1);}} />}
  </>;
  return <>
    {compact ? <View testID="robots-team-field">
      <TeamRowLayout />
      <SettingsCard>
        <SettingsAction label={t("team")} testID="robots-edit-team" actionLabel={t("editTeam")}
          hint={role ? (members ? t("memberCount",{count:members.length}) : t("autoRoster")) : t("ordinary")}
          onPress={()=>setRosterOpen(true)} />
      </SettingsCard>
    </View> : <SettingsSection title={t("team")} testID="robots-team-field">
      <TeamRowLayout />
      <SettingsCard>
        {rolePicker}
        {role && <SettingsAction label={t("teamMembers")} testID="robots-edit-roster"
          hint={crossProvider ? [rosterHint,t("mixedRoster")].join(language==="en"?" ":"。") : rosterHint}
          actionLabel={t("editRoster")} disabled={saving} onPress={()=>setRosterOpen(true)} />}
        {!rosterOpen && saveFailure}
        {statusRows}
      </SettingsCard>
    </SettingsSection>}
    {(compact || role) && rosterOpen && <Modal title={t(compact ? "team" : "teamMembers")} open onOpenChange={setRosterOpen}>
      <Modal.Content>
        {compact && <SettingsCard>{rolePicker}{statusRows}</SettingsCard>}
        {saveFailure}
        {role && <SettingsCard>
          <SettingsSwitch label={t("specify")} testID="robots-fixed-roster" disabled={saving || !!issue} value={!!members}
            hint={rosterHint} onValueChange={fixed=>void select(fixed ? initial : {lead})} />
          {guest ? <SettingsAction label={t("mixed")} testID="robots-add-guest"
            hint={t("guestHint",{role:[guest.name,engineNames[guest.engine ?? "codex"],guest.model].join(" · ")})}
            actionLabel={t("addGuest")} error={guest.issue ? diagnostic(guest.issue,locale) : undefined}
            disabled={saving || !!guest.issue || !!issue}
            onPress={()=>void select({lead,members:[...available,guest.id]})} />
            : !!otherProviders.length && <SettingsRow label={t("mixed")} hint={t("exchangeHint")} />}
          {(defaults.status==="error" || defaults.status==="invalid") &&
            <SettingsAction label={t("defaultLoadFailed")} error={defaults.error ? diagnostic(defaults.error,locale) : undefined}
              hint={t("chooseManually")} actionLabel={t("retry")} onPress={()=>void defaults.reload()} />}
          {!!defaultGuests.length && <SettingsAction label={t("defaultMembers")} testID="robots-apply-preset"
            hint={t("presetMembers",{names:defaultGuests.map(p=>p.name).join(language==="en"?", ":"、")})}
            actionLabel={t("applyPreset")} disabled={saving || !!issue}
            onPress={()=>void select({lead,members:[...available,...defaultGuests.map(p=>p.id)]})} />}
          {!!unavailable.length && <SettingsRow label={t("defaultSkipped")}
            hint={t("defaultSkippedHint",{names:unavailable.map(pair=>robots.find(p=>p.id===pair.member)?.name ?? t("removedRole")).join(language==="en"?", ":"、")})} />}
          {members && <>
            {[...otherProviders,...sameProvider].map(p=><SettingsSwitch key={p.id} testID={"robots-member-"+p.id}
              label={p.name} hint={[engineNames[p.engine ?? "codex"],p.model,p.thinkingOptionId].filter(Boolean).join(" · ")}
              error={p.issue ? diagnostic(p.issue,locale) : undefined} disabled={saving || (!!p.issue && !members.includes(p.id))}
              value={members.includes(p.id)} onValueChange={checked=>void select({lead,
                members:checked ? [...members,p.id] : members.filter(id=>id!==p.id)})} />)}
            {missing.map(id=><SettingsAction key={id} label={id} error={t("missingMember")}
              actionLabel={t("removeMember")} disabled={saving} onPress={()=>void select({lead,members:members.filter(item=>item!==id)})} />)}
            {!candidates.length && !missing.length && <SettingsRow label={t("noMembers")} />}
          </>}
          <SettingsRow label={t("firstMessage")} hint={t("boardHint")} />
        </SettingsCard>}
      </Modal.Content>
    </Modal>}
  </>;
}
