import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type PluginSurfaceProps, usePaseo, useRpc } from "@getpaseo/plugin/client";
import {
  SettingsAction, TextInput, SettingsCard, SettingsInput, SettingsRow, SettingsSection, SettingsSelect, SettingsSwitch,
} from "@getpaseo/plugin/client/ui";
import { GrantSection } from "./GrantSection";
import { RoleList } from "./RoleList";
import { editorRpc, type EditorAction, type Fields, type Grant } from "../shared/editor";

type Draft = { revision: string; grants: Grant[] };

export function Permissions({ host, theme }: PluginSurfaceProps) {
  return <RoleEditor key={host.id} hostId={host.id} colors={theme.colors} />;
}

function RoleEditor({ hostId, colors }: { hostId: string; colors: PluginSurfaceProps["theme"]["colors"] }) {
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
  const [message, setMessage] = useState("");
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
        setMessage("来源已登记，可勾选授权后一起保存。");
        return;
      }
      setDraft(null); setFields(null); setConfirmDelete(false); setFormKey(k => k + 1);
      if ((input.action === "create" || input.action === "update") && category !== null) setCategory(input.fields.category);
      if (input.action === "create" || input.action === "delete") { select(""); setAdding(false); setMessage(""); }
      else setMessage("角色已保存。新建会话会使用新的配置。");
    },
    onError: (error) => { setMessage(""); setProblem(error.message); },
  });
  const data = snapshot.data;
  const modelProvider = data?.profiles.find(p => p.id === selected)?.provider || "codex";
  const catalog = useQuery({
    queryKey:["robots-models", hostId, modelProvider], enabled:!!selected,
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
    <SettingsRow label={snapshot.isError ? "无法载入角色" : "正在载入角色…"} error={snapshot.error?.message} />
    {snapshot.isError && <SettingsAction label="重新读取主机配置" actionLabel="重试" onPress={reload} />}
  </SettingsCard></SettingsSection>;

  const creating = selected === "@new";
  const activeCategory = data.profiles.some(role => role.category === category) ? category : null;
  const baseFields = {name: "", category: activeCategory ?? "游戏开发", model: "", thinkingOptionId:null, systemPrompt: ""};
  const profile = creating ? {...baseFields, id: "", provider: "", state: "managed", grants: [] as Grant[]} :
    data.profiles.find(p => p.id === selected);
  const busy = change.isPending || snapshot.isFetching;
  function open(id: string) {
    select(id); setFormRevision(data!.revision); setFields(null); setDraft(null); setProblem(""); setMessage("");
    setConfirmDelete(false); setDetails(false); setAdding(false); setName(""); setPath(""); setFormKey(k => k + 1);
  }
  if (!profile) return <RoleList hostId={hostId} state={data} colors={colors} category={activeCategory}
    setCategory={setCategory} open={open} busy={busy} />;
  const values: Fields = fields ?? {name: profile.name, category: profile.category, model: profile.model,
    thinkingOptionId:profile.thinkingOptionId ?? null, systemPrompt: profile.systemPrompt};
  const modelId = values.model.trim();
  const models = catalog.data ?? [];
  const model = models.find(m => m.id === modelId) ?? models.find(m => m.aliases?.includes(modelId));
  const levels = (model?.thinkingOptions ?? []).map(t => ({value:t.id, label:t.label}));
  const strength = values.thinkingOptionId ?? "";
  const missingStrength = !!strength && !levels.some(t => t.value === strength);
  const modelChanged = creating || modelId !== profile.model || strength !== (profile.thinkingOptionId ?? "");
  const invalidChoice = modelChanged && (!model || missingStrength || catalog.isError);
  const dirty = !!(fields || draft);
  const grants = draft?.grants ?? profile.grants;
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
  const status = profile.state === "managed" ? "已绑定" : profile.state === "unbound" ? "等待绑定启动入口" : "未纳入白名单管理";
  return <>
    <SettingsSection title={creating ? "新建角色" : profile.name}><SettingsCard>
      <SettingsAction label={creating ? "新角色" : status} hint={profile.id || undefined} actionLabel={dirty ? "放弃修改并返回" : "返回角色列表"}
        disabled={busy} onPress={() => open("")} />
    </SettingsCard></SettingsSection>
    {profile.state === "managed" ? <>
      <SettingsSection title="角色配置"><SettingsCard>
        {([["name", "名字"], ["category", "分类"]] as const).map(([key, label]) =>
          <SettingsInput key={key + formKey} label={label} initialValue={values[key]} disabled={busy}
            onChangeText={value => setFields({...values, [key]:value})} />)}
        <SettingsSelect label="Codex 模型" value={model?.id || modelId || "选择模型"}
          disabled={busy || catalog.isError || !models.length}
          options={models.map(m => ({value:m.id, label:m.label || m.id}))}
          hint={catalog.isLoading ? "正在读取主机的模型目录…" :
            modelId && !model && catalog.isSuccess ? "已保存的模型已不在当前目录中，可以选择其他模型。" : undefined}
          onValueChange={id => {
            const next = models.find(m => m.id === id);
            if (!next) return;
            const keepStrength = next.thinkingOptions?.some(t => t.id === strength);
            setFields({...values, model:next.id, thinkingOptionId:keepStrength ? strength : null});
          }} />
        {(catalog.isError || (catalog.isSuccess && !models.length)) && <SettingsAction
          label={catalog.isError ? "无法读取主机的模型目录" : "当前没有可选模型"} actionLabel="重试"
          disabled={catalog.isFetching} onPress={() => { void catalog.refetch(); }} />}
        <SettingsSelect label="思考强度" value={missingStrength && model ? "请选择强度" : model ? strength : ""}
          disabled={busy || catalog.isError || !model || (!strength && !levels.length)}
          options={[{value:"", label:"跟随模型默认"}, ...levels]}
          hint={model && missingStrength ? `已保存的强度 ${strength} 不在该模型的可选项中。` : undefined}
          onValueChange={value => setFields({...values, thinkingOptionId:value || null})} />
        <SettingsRow label="系统提示词"><TextInput value={values.systemPrompt} multiline editable={!busy}
          accessibilityLabel="系统提示词" placeholder="职责、工作方式和交付要求" onChangeText={(value: string) => setFields({...values, systemPrompt:value})}
          style={{minHeight:110, padding:10, color:colors.foreground, borderWidth:1, borderRadius:6, borderColor:colors.border}} /></SettingsRow>
      </SettingsCard></SettingsSection>
      <SettingsSection title="授权范围"><SettingsCard>
        <SettingsRow label={count("skill") + " 个 Skill · " + count("mcp") + " 个 MCP 服务器"}
          hint="勾选后保存。空名单表示该角色没有对应授权。" />
        {data.warnings?.map(w => <SettingsRow key={w} label={w} />)}
        <SettingsSwitch label="显示来源路径和摘要" value={showDetails} onValueChange={setDetails} />
      </SettingsCard></SettingsSection>
      {(["skill", "mcp"] as const).map(kind => <GrantSection key={selected + kind} kind={kind}
        options={data.options} grants={grants} saved={profile.grants} busy={busy} showDetails={showDetails} update={update} />)}
      <SettingsSection title="更改"><SettingsCard>
        <SettingsAction label={dirty ? "有未保存的修改" : "角色设置"} actionLabel={creating ? "创建角色" : "保存角色"}
          disabled={busy || invalidChoice || !values.name.trim() || !values.model.trim() || !values.category.trim() || (!creating && !dirty)}
          onPress={() => change.mutate(creating ? {action:"create", fields:values, grants, revision:formRevision} :
            {action:"update", profile:profile.id, fields:values, grants, revision:formRevision})} />
        {dirty && <SettingsAction label="还原未保存的修改" actionLabel="撤销更改" disabled={busy}
          onPress={() => {setFields(null); setDraft(null); setFormKey(k=>k+1); setProblem("");}} />}
        {message && <SettingsRow label={message} />}
        {problem && <SettingsAction label="配置未更新" error={problem} actionLabel="重新载入"
          hint="重新载入会放弃本次未保存的选择。" disabled={busy} onPress={reload} />}
      </SettingsCard></SettingsSection>
      <SettingsSection title="添加技能或 MCP"><SettingsCard>
        <SettingsSwitch label="登记新的技能或 MCP 来源" value={adding} disabled={busy}
          onValueChange={setAdding} />
        {adding && <>
          <SettingsSelect<"skill" | "mcp"> label="类型" value={kind} disabled={busy} onValueChange={setKind}
            options={[{ label: "Skill", value: "skill" }, { label: "MCP 服务器", value: "mcp" }]} />
          <SettingsInput label="主机上的绝对路径" initialValue={sourcePath} onChangeText={setPath} disabled={busy}
            placeholder={kind === "skill" ? "/…/SKILL.md" : "/…/servers.json"} />
          {kind === "mcp" && <SettingsInput label="来源文件中的服务器名称" initialValue={serverName} onChangeText={setName}
            disabled={busy} placeholder="microsoft-learn" />}
          <SettingsAction label="验证并登记" actionLabel="登记来源"
            hint="保存文件的 SHA-256 摘要。登记后仍需为角色勾选授权。"
            disabled={busy || !sourcePath.trim() || (kind === "mcp" && !serverName.trim())}
            onPress={() => change.mutate({ action: "register", revision: formRevision,
              kind, path: sourcePath.trim(), name: kind === "mcp" ? serverName.trim() : "" })} />
        </>}
      </SettingsCard></SettingsSection>
      {!creating && <SettingsSection title="删除角色"><SettingsCard>
        {confirmDelete && <SettingsAction label="删除后，该角色将无法新建或恢复受管会话。已有聊天记录保留。" actionLabel="取消" onPress={() => setConfirmDelete(false)} />}
        <SettingsAction label={profile.name} actionLabel={confirmDelete ? "确认删除角色" : "删除角色"} disabled={busy}
          onPress={() => confirmDelete ? change.mutate({action:"delete", revision:formRevision, profile:profile.id}) : setConfirmDelete(true)} />
      </SettingsCard></SettingsSection>}
    </> : <SettingsSection title="启动配置"><SettingsCard>
      <SettingsRow label={status} hint="此角色沿用现有 provider 设置。完成白名单启动入口绑定后，可在这里编辑授权。" />
    </SettingsCard></SettingsSection>}
  </>;
}
