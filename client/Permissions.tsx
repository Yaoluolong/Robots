import { enforcementLabels, useRobotText } from "./messages";
import { diagnostic } from "../shared/diagnostics";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type PluginSurfaceProps, usePaseo, useRpc, useSettings } from "@getpaseo/plugin/client";
import {
  SettingsAction, TextInput, SettingsCard, SettingsInput, SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch,
} from "@getpaseo/plugin/client/ui";
import { GrantSection } from "./GrantSection";
import { RoleList } from "./RoleList";
import { editorRpc, engines, engineNames, teamDefaults, type Engine, type EditorAction, type EditorState, type Fields, type Grant } from "../shared/editor";
import { emptyGuardrail, guardrailSchema, enforcementFor, type NativeGuardrail } from "../shared/capabilities";
import { teamChoices } from "./team-selection";

type Draft = { revision: string; grants: Grant[] };

export function Permissions({ host, theme }: PluginSurfaceProps) {
  return <RoleEditor key={host.id} hostId={host.id} colors={theme.colors} />;
}

function DefaultMembers({lead, profiles, disabled}: {
  lead:string; profiles:EditorState["profiles"]; disabled:boolean;
}) {
  const {t,locale} = useRobotText();
  const defaults = useSettings(teamDefaults);
  if (defaults.status==="loading") return null;
  if (defaults.status!=="ready") return <SettingsSection title={t("defaultWorkspace")}><SettingsCard>
    <SettingsAction label={t("defaultsMissing")} error={defaults.error ? diagnostic(defaults.error,locale) : undefined} actionLabel={t("retry")} onPress={()=>void defaults.reload()} />
  </SettingsCard></SettingsSection>;
  const roles = profiles.filter(p=>p.state==="managed" || p.state==="native");
  const {otherProviders,defaultGuests,unavailable} = teamChoices(roles,lead,defaults.values.pairs);
  if (!unavailable.length && !otherProviders.length) return null;
  const saveMember = (id:string, checked:boolean) => {
    const pairs = defaults.values.pairs.filter(p=>p.lead!==lead || p.member!==id);
    if (checked) {
      const member = otherProviders.find(p=>p.id===id && !p.issue);
      if (!member) return;
      pairs.push({lead,member:id,provider:member.provider,model:member.model});
    }
    void defaults.save({pairs},defaults.revision);
  };
  return <SettingsSection title={t("defaultLead")}><SettingsCard>
    <SettingsRow label={t("defaultMembers")}
      hint={t("defaultHint")} />
    {unavailable.map(pair=><SettingsAction key={"stale-"+pair.member}
      label={roles.find(p=>p.id===pair.member)?.name ?? t("removedRole")}
      hint={t("defaultStale",{role:pair.provider+" · "+pair.model})}
      disabled={disabled || defaults.saving} actionLabel={t("clearDefault")} onPress={()=>saveMember(pair.member,false)} />)}
    {otherProviders.map(p=><SettingsSwitch key={p.id} testID={"robots-default-member-"+p.id}
      label={p.name} hint={[engineNames[p.engine ?? "codex"],p.model,p.thinkingOptionId].filter(Boolean).join(" · ")}
      disabled={disabled || defaults.saving || !!p.issue} error={p.issue ? diagnostic(p.issue,locale) : undefined}
      value={defaultGuests.some(member=>member.id===p.id)} onValueChange={checked=>saveMember(p.id,checked)} />)}
    {!!defaults.saveError && <SettingsAction label={t("defaultFailed")} error={diagnostic(defaults.saveError,locale)}
      actionLabel={t("reload")} onPress={()=>void defaults.reload()} />}
  </SettingsCard></SettingsSection>;
}

function GuardrailEditor({engine, value, busy, colors, change}:{
  engine:Engine; value:NativeGuardrail; busy:boolean; colors:PluginSurfaceProps["theme"]["colors"];
  change:(value:NativeGuardrail)=>void;
}) {
  const {t} = useRobotText();
  const on = value.mode==="enforced";
  const level=enforcementFor(engine);
  const hard=level==="hard-hook";
  const entries = [
    ["writePaths",t("guardWrite"),t("guardWriteHint")],
    ["shellCommands",t("guardShell"),t("guardShellHint")],
    ["allowMcpTools",t("guardMcp"),t("guardMcpHint")],
  ] as const;
  return <SettingsSection title={engineNames[engine]+" "+t(hard ? "guardHard" : "guardGate")}><SettingsCard>
    <SettingsRow label={t(enforcementLabels[level])} hint={level+" · "+t(hard ? "guardHardHint" : "guardGateHint")} />
    <SettingsSwitch label={t(hard ? "guardHardSwitch" : "guardGateSwitch")} value={on} disabled={busy} testID="robots-guardrail"
      hint={on ? t("guardEnabled") : t("guardDisabled",{provider:engineNames[engine]})}
      onValueChange={checked=>change({...value,mode:checked?"enforced":"off"})} />
    {on && entries.map(([key,label,hint])=><SettingsRow key={key} label={label} hint={hint}>
      <TextInput accessibilityLabel={label} testID={"robots-guard-"+key} editable={!busy} multiline autoCapitalize="none"
        autoCorrect={false} value={value[key].join("\n")} onChangeText={(text:string)=>change({...value,[key]:text.split(/\r?\n/)})}
        style={{minHeight:78,padding:10,color:colors.foreground,borderWidth:1,borderColor:colors.border,borderRadius:6}} />
    </SettingsRow>)}
    {on && <SettingsSwitch label={t("guardWeb")} value={value.allowWebSearch} disabled={busy}
      onValueChange={checked=>change({...value,allowWebSearch:checked})} />}
    {on && <SettingsSwitch label={t("guardSubagents")} value={value.allowSubagents} disabled={busy}
      hint={t(hard ? "guardSubagentsHard" : "guardSubagentsGate")}
      onValueChange={checked=>change({...value,allowSubagents:checked})} />}
  </SettingsCard></SettingsSection>;
}

function RoleEditor({ hostId, colors }: { hostId: string; colors: PluginSurfaceProps["theme"]["colors"] }) {
  const {t, locale} = useRobotText();
  const rpc = useRpc(editorRpc);
  const paseo = usePaseo();
  const cache = useQueryClient();
  const queryKey = ["role-permissions", hostId];
  const snapshot = useQuery({ queryKey, queryFn: () => rpc({ action: "read" }),
    retry: false, refetchOnWindowFocus: false });
  const [category, setCategory] = useState<string | null>(null);
  const [fields, setFields] = useState<Fields | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [formRevision, setFormRevision] = useState("");
  const [formKey, setFormKey] = useState(0);
  const [selected, select] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [showDetails, setDetails] = useState(false);
  const [adding, setAdding] = useState(false);
  const [kind, setKind] = useState<"skill" | "mcp">("skill");
  const [sourcePath, setPath] = useState("");
  const [serverName, setName] = useState("");
  const [message, setMessage] = useState<"registered" | "saved" | "">("");
  const [problem, setProblem] = useState("");
  const change = useMutation({
    mutationFn: (input: EditorAction) => rpc(input),
    onSuccess: (fresh, input) => {
      cache.setQueryData(queryKey, fresh);
      setProblem("");
      setFormRevision(fresh.revision);
      if (input.action === "register") {
        setDraft(previous => previous && {...previous,revision:fresh.revision});
        setAdding(false); setPath(""); setName("");
        setMessage("registered");
        return;
      }
      setDraft(null); setFields(null); setConfirmDelete(false); setFormKey(k => k + 1);
      if ((input.action === "create" || input.action === "update") && category !== null) setCategory(input.fields.category);
      if (input.action === "create" || input.action === "delete") { select(""); setAdding(false); setMessage(""); }
      else setMessage("saved");
    },
    onError: (error) => { setMessage(""); setProblem(error.message); },
  });
  const data = snapshot.data;
  const existing = data?.profiles.find(p=>p.id===selected);
  const engine = fields?.engine ?? existing?.engine ?? "codex";
  const native = engine !== "codex";
  const modelProvider = existing?.provider ?? engine;
  const catalog = useQuery({
    queryKey:["robots-models", hostId, modelProvider], enabled:selected==="@new" || existing?.state==="managed" || existing?.state==="native",
    queryFn:async () => {
      const result = await paseo.providers.listModels(modelProvider);
      if (result.error) throw new Error(result.error);
      return (result.models ?? []).filter(m => m.isSelectable !== false);
    },
    staleTime:60_000,
  });
  async function reload() {
    const refreshed = await snapshot.refetch();
    if (refreshed.isError) { setProblem(refreshed.error.message); return; }
    setDraft(null); setFields(null); setFormRevision(refreshed.data?.revision ?? ""); setConfirmDelete(false); setFormKey(k => k+1); setMessage(""); setProblem("");
  }
  if (!data) return <SettingsSection title="Robots"><SettingsCard>
    <SettingsRow label={snapshot.isError ? t("loadFailed") : t("loading")} error={snapshot.error ? diagnostic(snapshot.error.message, locale) : undefined} />
    {snapshot.isError && <SettingsAction label={t("readConfig")} actionLabel={t("retry")} onPress={reload} />}
  </SettingsCard></SettingsSection>;

  const creating = selected === "@new";
  const activeCategory = data.profiles.some(role => role.category === category) ? category : null;
  const baseFields = {engine, name: "", category: activeCategory ?? (data.profiles.some(p => p.category === "游戏开发") || locale.startsWith("zh") ? "游戏开发" : "Game Development"), model: "", thinkingOptionId:null, systemPrompt: ""};
  const profile = creating ? {...baseFields, id: "", provider: "", state: "managed", grants: [] as Grant[]} :
    existing;
  const busy = change.isPending || snapshot.isFetching;
  function open(id: string) {
    select(id); setFormRevision(data!.revision); setFields(null); setDraft(null); setProblem(""); setMessage("");
    setConfirmDelete(false); setDetails(false); setAdding(false); setName(""); setPath(""); setFormKey(k => k + 1);
  }
  if (!profile) return <RoleList hostId={hostId} state={data} colors={colors} category={activeCategory}
    setCategory={setCategory} open={open} busy={busy} />;
  const values: Fields = fields ?? {engine, name: profile.name, category: profile.category, model: profile.model,
    thinkingOptionId:profile.thinkingOptionId ?? null, systemPrompt:profile.systemPrompt,
    ...(existing?.notes!==undefined ? {notes:existing.notes} : {}),
    ...(existing?.guardrail ? {guardrail:existing.guardrail} : {})};
  const clean = (lines:string[])=>lines.map(line=>line.trim()).filter(Boolean);
  const guard = values.guardrail;
  const parsed = guard && guardrailSchema.safeParse({...guard,writePaths:clean(guard.writePaths),
    shellCommands:clean(guard.shellCommands),allowMcpTools:clean(guard.allowMcpTools)});
  const saveValues = parsed?.success ? {...values,guardrail:parsed.data} : values;
  const guardError = parsed && !parsed.success ? parsed.error.issues[0]?.message : undefined;
  const modelId = values.model.trim();
  const models = catalog.data ?? [];
  const model = models.find(m => m.id === modelId) ?? models.find(m => m.aliases?.includes(modelId));
  const effortLabels = new Map(Object.entries({
    minimal:t("effortMinimal"), low:t("effortLow"), medium:t("effortMedium"), high:t("effortHigh"),
    xhigh:t("effortXhigh"), max:t("effortMax"), ultra:t("effortUltra"), none:t("effortNone"),
  }));
  const levels = (model?.thinkingOptions ?? []).map(option => ({value:option.id, label:effortLabels.get(option.id) ?? option.label}));
  const strength = values.thinkingOptionId ?? "";
  const missingStrength = !!strength && !levels.some(t => t.value === strength);
  const modelChanged = creating || modelId !== profile.model || strength !== (profile.thinkingOptionId ?? "");
  const invalidChoice = modelChanged && (!model || missingStrength || catalog.isError);
  const dirty = !!(fields || draft);
  const grants = native ? [] : draft?.grants ?? profile.grants;
  const update = (id: string, next: Grant | null) => {
    const updated = grants.filter(g => g.id !== id);
    if (next) updated.push(next);
    const signature = (items: Grant[]) => JSON.stringify(items.map(g => [g.id, g.tools?.slice().sort() ?? null])
      .sort(([a], [b]) => String(a).localeCompare(String(b))));
    setDraft(signature(updated) === signature(profile.grants) ? null :
      { revision: draft?.revision ?? formRevision, grants: updated });
    setMessage(""); setProblem("");
  };
  const count = (type: "skill" | "mcp") => data.options.filter(o => o.kind === type && grants.some(g => g.id === o.id)).length;
  const status = native ? engineNames[engine]+" · "+(guard?.mode==="enforced" ? enforcementFor(engine) : t("native")) : profile.state === "managed" ? t("bound") : profile.state === "unbound" ? t("binding") : t("unmanaged");
  return <>
    <SettingsSection title={creating ? t("newRole") : profile.name}><SettingsCard>
      <SettingsAction label={creating ? t("newDraft") : status} hint={profile.id || undefined} actionLabel={dirty ? t("discardBack") : t("back")}
        disabled={busy} onPress={() => open("")} />
    </SettingsCard></SettingsSection>
    {profile.state === "managed" || profile.state === "native" ? <>
      <SettingsSection title={t("configuration")}><SettingsCard>
        {([["name", t("name")], ["category", t("category")]] as const).map(([key, label]) =>
          <SettingsInput key={key + formKey} label={label} initialValue={values[key]} disabled={busy}
            onChangeText={value => setFields({...values, [key]:value})} />)}
        <SettingsSelect<Engine> label={t("provider")} value={engine} disabled={busy || !creating}
          options={engines.map(value=>({value,label:engineNames[value]}))}
          hint={creating ? t("providerHint") : t("locked")}
          onValueChange={next=>{
            if (!creating || next===engine) return;
            const {guardrail:_,notes,...common}=values;
            setFields({...common, ...(next!=="codex" && notes!==undefined?{notes}:{}),engine:next,model:"",thinkingOptionId:null});
            setAdding(false); setProblem(""); setMessage("");
          }} />
        <SettingsSelect key={modelProvider} label={engineNames[engine]+" "+t("model")} value={model?.id || modelId || t("chooseModel")}
          disabled={busy || catalog.isError || !models.length}
          options={models.map(m => ({value:m.id, label:m.label || m.id}))}
          hint={catalog.isLoading ? t("loadingModels") :
            modelId && !model && catalog.isSuccess ? t("missingModel") : undefined}
          onValueChange={id => {
            const next = models.find(m => m.id === id);
            if (!next) return;
            const keepStrength = next.thinkingOptions?.some(t => t.id === strength);
            setFields({...values, model:next.id, thinkingOptionId:keepStrength ? strength : null});
          }} />
        {(catalog.isError || (catalog.isSuccess && !models.length)) && <SettingsAction
          label={catalog.isError ? t("modelFailed") : t("noModels")} actionLabel={t("retry")}
          disabled={catalog.isFetching} onPress={() => { void catalog.refetch(); }} />}
        <SettingsSelect label={t("effort")} value={missingStrength && model ? t("chooseEffort") : model ? strength : ""}
          disabled={busy || catalog.isError || !model || (!strength && !levels.length)}
          options={[{value:"", label:t("modelDefault")}, ...levels]}
          hint={model && missingStrength ? t("missingEffort", {effort:strength}) : undefined}
          onValueChange={value => setFields({...values, thinkingOptionId:value || null})} />
        {native && <SettingsInput key={"notes"+formKey} label={t("guardNotes")} initialValue={values.notes ?? ""} disabled={busy}
          hint={t("guardNotesHint")}
          onChangeText={value=>setFields({...values,notes:value.slice(0,400)})} />}
        <SettingsRow label={t("prompt")}><TextInput value={values.systemPrompt} multiline editable={!busy}
          accessibilityLabel={t("prompt")} placeholder={t("promptHint")} onChangeText={(value: string) => setFields({...values, systemPrompt:value})}
          style={{minHeight:110, padding:10, color:colors.foreground, borderWidth:1, borderRadius:6, borderColor:colors.border}} /></SettingsRow>
      </SettingsCard></SettingsSection>
      {!creating && <DefaultMembers key={profile.id} lead={profile.id} profiles={data.profiles} disabled={busy || dirty} />}
      {native ? <GuardrailEditor engine={engine} value={guard ?? emptyGuardrail} busy={busy} colors={colors}
        change={guardrail=>setFields({...values,guardrail})} /> : <>
      <SettingsSection title={t("grants")}><SettingsCard>
        <SettingsRow label={t(enforcementLabels["codex-launcher"])} hint={"codex-launcher · "+t("guardCodexHint")} />
        <SettingsRow label={t("grantCount", {skills:count("skill"), servers:count("mcp")})}
          hint={t("grantHint")} />
        {data.warnings?.map(w => <SettingsRow key={w} label={diagnostic(w, locale)} />)}
        <SettingsSwitch label={t("details")} value={showDetails} onValueChange={setDetails} />
      </SettingsCard></SettingsSection>
      {(["skill", "mcp"] as const).map(kind => <GrantSection key={selected + kind} kind={kind}
        options={data.options} grants={grants} saved={profile.grants} busy={busy} showDetails={showDetails} update={update} />)}
      </>}
      <SettingsSection title={t("changes")}><SettingsCard>
        <SettingsAction label={dirty ? t("unsaved") : t("settings")} actionLabel={creating ? t("create") : t("save")}
          error={guardError ? diagnostic(guardError,locale) : undefined}
          disabled={busy || invalidChoice || !!guardError || !values.name.trim() || !values.model.trim() || !values.category.trim() || (!creating && !dirty)}
          onPress={() => change.mutate(creating ? {action:"create", fields:saveValues, grants, revision:formRevision} :
            {action:"update", profile:profile.id, fields:saveValues, grants, revision:formRevision})} />
        {dirty && <SettingsAction label={t("revert")} actionLabel={t("undo")} disabled={busy}
          onPress={() => {setFields(null); setDraft(null); setFormKey(k=>k+1); setProblem("");}} />}
        {message && <SettingsRow label={t(message)} />}
        {problem && <SettingsAction label={t("updateFailed")} error={diagnostic(problem, locale)} actionLabel={t("reload")}
          hint={t("reloadHint")} disabled={busy} onPress={reload} />}
      </SettingsCard></SettingsSection>
      {!native && <SettingsSection title={t("addSource")}><SettingsCard>
        <SettingsSwitch label={t("registerNew")} value={adding} disabled={busy}
          onValueChange={setAdding} />
        {adding && <>
          <SettingsSelect<"skill" | "mcp"> label={t("type")} value={kind} disabled={busy} onValueChange={setKind}
            options={[{ label: "Skill", value: "skill" }, { label: t("server"), value: "mcp" }]} />
          <SettingsInput label={t("path")} initialValue={sourcePath} onChangeText={setPath} disabled={busy}
            placeholder={kind === "skill" ? "/…/SKILL.md" : "/…/servers.json"} />
          {kind === "mcp" && <SettingsInput label={t("serverName")} initialValue={serverName} onChangeText={setName}
            disabled={busy} placeholder="microsoft-learn" />}
          <SettingsAction label={t("verify")} actionLabel={t("register")}
            hint={t("registerHint")}
            disabled={busy || !sourcePath.trim() || (kind === "mcp" && !serverName.trim())}
            onPress={() => change.mutate({ action: "register", revision: formRevision,
              kind, path: sourcePath.trim(), name: kind === "mcp" ? serverName.trim() : "" })} />
        </>}
      </SettingsCard></SettingsSection>}
      {!creating && <SettingsSection title={t("deleteRole")}><SettingsCard>
        {confirmDelete && <SettingsAction label={native ? t("nativeDelete") : t("deleteHint")} actionLabel={t("cancel")} onPress={() => setConfirmDelete(false)} />}
        <SettingsAction label={profile.name} actionLabel={confirmDelete ? t("confirmDelete") : t("deleteRole")} disabled={busy}
          onPress={() => confirmDelete ? change.mutate({action:"delete", revision:formRevision, profile:profile.id}) : setConfirmDelete(true)} />
      </SettingsCard></SettingsSection>}
    </> : <SettingsSection title={t("launchConfig")}><SettingsCard>
      <SettingsRow label={status} hint={t("bindHint")} />
    </SettingsCard></SettingsSection>}
  </>;
}
