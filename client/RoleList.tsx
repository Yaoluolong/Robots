import { TextInput } from "@getpaseo/plugin/client/ui";
import { diagnostic } from "../shared/diagnostics";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { defineTranslations, useTranslation, usePaseo } from "@getpaseo/plugin/client";
import { Pressable, Text, View } from "react-native";
import type { PluginTheme } from "@getpaseo/plugin";
import { engineNames, type EditorState } from "../shared/editor";

const messages = defineTranslations({resources:{
  en:{search:"Search roles, providers, models, Skills or MCP", clear:"Clear", missing:"No matching roles", native:"Provider permissions", "all": "All", "create": "New Robot", "edit": "Edit", "sessions": "Sessions in use", "none": "None", "unbound": "Unbound", "loading": "Loading…", "unavailable": "Unavailable", "noGrants": "No allowlist bound", "empty": "No robots yet", "separator": ", "},
  "zh-CN":{search:"搜索角色、提供方、模型、Skill 或 MCP", clear:"清空", missing:"没有匹配的角色", native:"使用提供方原生权限", "all": "全部", "create": "新建角色", "edit": "编辑", "sessions": "使用中的会话", "none": "无", "unbound": "未绑定", "loading": "读取中…", "unavailable": "暂不可用", "noGrants": "未绑定白名单", "empty": "暂无角色", "separator": "、"},
}});

type PluginThemeColors = PluginTheme["colors"];

function GrantLine({label, names, colors}: {label: string; names: string[]; colors: PluginThemeColors}) {
  const [hovered, hover] = useState(false);
  const [focused, focus] = useState(false);
  const [pinned, pin] = useState(false);
  const {t} = useTranslation(messages);
  const text = names.join(t("separator")) || t("none");
  return <Pressable accessibilityLabel={label + " · " + text}
    onHoverIn={() => hover(true)} onHoverOut={() => hover(false)}
    onFocus={() => focus(true)} onBlur={() => focus(false)} onPress={() => pin(!pinned)}
    style={{flexDirection:"row", alignItems:"flex-start", minWidth:0, gap:8, paddingVertical:2}}>
    <Text style={{width:40, color:colors.foregroundMuted, fontSize:13}}>{label}</Text>
    <Text numberOfLines={hovered || focused || pinned ? undefined : 1} ellipsizeMode="tail"
      style={{flex:1, minWidth:0, color:names.length ? colors.foreground : colors.foregroundMuted, fontSize:13}}>{text}</Text>
  </Pressable>;
}

function Action({label, onPress, disabled, colors}: {
  label:string; onPress:()=>void; disabled:boolean; colors:PluginThemeColors;
}) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress}
    style={{alignSelf:"center", paddingHorizontal:13, paddingVertical:6, borderRadius:16, borderWidth:1,
      borderColor:colors.border, backgroundColor:colors.surface2, opacity:disabled ? 0.5 : 1}}>
    <Text style={{fontSize:14, color:colors.foreground, fontWeight:"600"}}>{label}</Text>
  </Pressable>;
}

async function readSessionCounts(paseo: ReturnType<typeof usePaseo>) {
  const counts = new Map<string, number>();
  const seen = new Set<string>();
  const cursors = new Set<string>();
  let cursor: string | undefined;
  while (true) {
    const {entries, pageInfo} = await paseo.agents.list({
      includeBackground:true, filter:{includeArchived:false, includeBackground:true},
      sort:[{key:"created_at", direction:"asc"}], page:{limit:200, cursor},
    });
    for (const {agent} of entries) {
      if (agent.archivedAt || seen.has(agent.id)) continue;
      seen.add(agent.id);
      const role = agent.metadata?.["robots.member"] ?? agent.metadata?.["robots.lead"];
      const key = typeof role==="string" && role.startsWith("robot-native-") ? role : agent.provider;
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    if (!pageInfo.hasMore) return counts;
    if (!pageInfo.nextCursor || cursors.has(pageInfo.nextCursor)) throw new Error("会话分页未完成");
    cursor = pageInfo.nextCursor;
    cursors.add(cursor);
  }
}

export function RoleList({hostId, state, colors, category, setCategory, open, busy}: {
  hostId:string; state:EditorState; colors:PluginThemeColors; category:string|null; setCategory:(value:string|null)=>void;
  open:(id:string)=>void; busy:boolean;
}) {
  const paseo = usePaseo();
  const {t, locale} = useTranslation(messages);
  const usage = useQuery({queryKey:["robots-sessions-count", hostId], queryFn:() => readSessionCounts(paseo), refetchInterval:5000, retry:1});
  const categories = Array.from(new Set(state.profiles.map(role=>role.category)));
  const [search,setSearch] = useState("");
  const normalize = (value:string)=>value.normalize("NFKC").toLocaleLowerCase();
  const terms = normalize(search).split(/\s+/).filter(Boolean);
  const options = new Map(state.options.map(item=>[item.id,item]));
  const roles = state.profiles.filter(role=>{
    if (category && role.category!==category) return false;
    if (!terms.length) return true;
    const text = normalize([role.name,role.id,role.category,role.model,role.provider,role.engine && engineNames[role.engine],
      ...role.grants.map(grant=>options.get(grant.id)?.name)].join(" "));
    return terms.every(term=>text.includes(term));
  });
  return <View style={{gap:12}}>
    <View style={{flexDirection:"row", alignItems:"center", flexWrap:"wrap", gap:10, justifyContent:"space-between"}}>
      <View accessibilityRole="tablist" style={{flexDirection:"row", alignItems:"center", flexWrap:"wrap", gap:4, flexShrink:1}}>
        {[null, ...categories].map(value=>{
          const active = category===value;
          return <Pressable key={value===null ? "all" : "category-"+value} accessibilityRole="tab"
            accessibilityState={{selected:active}} onPress={()=>setCategory(value)}
            style={{paddingVertical:7, paddingHorizontal:12, borderBottomWidth:2, borderColor:active ? colors.foreground : "transparent"}}>
            <Text style={{color:active ? colors.foreground : colors.foregroundMuted, fontWeight:active ? "600" : "400"}}>{value ?? t("all")}</Text>
          </Pressable>;
        })}
      </View>
      <Action label={t("create")} colors={colors} disabled={busy} onPress={()=>open("@new")} />
    </View>
    <View style={{flexDirection:"row",alignItems:"center",gap:8}}>
      <TextInput testID="robots-role-search" accessibilityLabel={t("search")}
        placeholder={t("search")} placeholderTextColor={colors.foregroundMuted}
        value={search} onChangeText={setSearch} autoCapitalize="none" autoCorrect={false}
        style={{flex:1,minWidth:0,color:colors.foreground,backgroundColor:colors.surface1,paddingHorizontal:12,
          height:38,borderColor:colors.border,borderWidth:1,borderRadius:9}} />
      {!!search && <Action label={t("clear")} colors={colors} disabled={false} onPress={()=>setSearch("")} />}
    </View>
    <View style={{borderWidth:1, borderColor:colors.border, borderRadius:10, backgroundColor:colors.surface1}}>
      {roles.map((role, index)=>{
        const native = role.state==="native";
        const active = native || role.state==="managed";
        const sessionsCount = active && !usage.isError && usage.data
          ? usage.data.get(native ? role.id : role.provider) ?? 0 : null;
        const usageText = sessionsCount ?? (!active ? t("unbound") : usage.isError ? t("unavailable") : t("loading"));
        const grants = role.grants.map(g=>options.get(g.id));
        const names = (kind:"skill"|"mcp") => grants.filter(item=>item?.kind===kind).map(item=>item!.name);
        return <View key={role.id} style={{paddingHorizontal:16, paddingVertical:12, gap:4, minWidth:0,
          borderTopWidth:index ? 1 : 0, borderColor:colors.border}}>
          <View style={{flexDirection:"row", alignItems:"center", gap:8}}>
            <View style={{flex:1, minWidth:0, gap:2}}>
              <Text style={{fontWeight:"600", color:colors.foreground, fontSize:15}}>{role.name}</Text>
              <Text style={{fontSize:12, color:colors.foregroundMuted}}>{active && engineNames[role.engine ?? "codex"]+" · "}{role.model}  ·  {t("sessions")} {usageText}</Text>
            </View>
            <Action label={t("edit")} colors={colors} disabled={busy} onPress={()=>open(role.id)} />
          </View>
          {active ? <>
            {!!role.issue && <Text accessibilityRole="alert" style={{color:colors.statusDanger, fontSize:13}}>{diagnostic(role.issue, locale)}</Text>}
            {native ? <Text style={{color:colors.foregroundMuted,fontSize:13}}>{t("native")}</Text> : <>
            <GrantLine label="Skills" names={names("skill")} colors={colors} />
            <GrantLine label="MCP" names={names("mcp")} colors={colors} />
            </>}
          </> : <Text style={{color:colors.foregroundMuted}}>{t("noGrants")}</Text>}
        </View>;
      })}
      {!roles.length && <Text style={{padding:16, color:colors.foregroundMuted}}>{terms.length ? t("missing") : t("empty")}</Text>}
    </View>
  </View>;
}
