import { useRobotText } from "./messages";
import { diagnostic } from "../shared/diagnostics";
import { useRef, useState, type ComponentRef } from "react";
import { Pressable, Text, View } from "react-native";
import { Icon, ScrollView, SettingsRow, TextInput } from "@getpaseo/plugin/client/ui";
import type { PluginTheme } from "@getpaseo/plugin";
import { engineNames, type EditorState } from "../shared/editor";
import { RoleDropdown } from "./web";

type Role = EditorState["profiles"][number];

export function RolePicker({roles, value, disabled, colors, inline = false, onSelect}: {
  roles: Role[]; value: string; disabled: boolean; colors: PluginTheme["colors"];
  inline?: boolean;
  onSelect: (id: string) => void;
}) {
  const {t, locale} = useRobotText();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState(new Map<string, boolean>());
  const trigger = useRef<ComponentRef<typeof View>>(null);
  const selected = roles.find(role => role.id === value);
  const terms = search.normalize("NFKC").toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
  const groups = new Map<string, Role[]>();
  for (const role of roles) {
    const text = (role.name + " " + role.category + " " + engineNames[role.engine ?? "codex"] + " " + role.model).normalize("NFKC").toLocaleLowerCase();
    if (!terms.every(term => text.includes(term))) continue;
    const group = groups.get(role.category) ?? [];
    group.push(role);
    groups.set(role.category, group);
  }
  function toggle() {
    if (!open) { setSearch(""); setExpanded(new Map()); }
    setOpen(!open);
  }
  function choose(id: string) {
    setOpen(false);
    trigger.current?.focus();
    onSelect(id);
  }
  const label = selected ? selected.category + " · " + selected.name : value ? t("chooseLead") : t("ordinary");
  const options = open && <>
        <Pressable accessibilityRole="radio" accessibilityLabel={t("ordinary")} accessibilityState={{checked:!value}}
          onPress={() => choose("")} style={{flexDirection:"row", alignItems:"center", gap:8, padding:12}}>
          <Text style={{color:colors.foreground, flex:1}}>{t("ordinary")}</Text>
          {!value && <Icon name="Check" size={16} color={colors.accent} />}
        </Pressable>
        {Array.from(groups, ([category, items]) => {
          const visible = expanded.get(category) ?? terms.length > 0;
          return <View key={category} style={{borderTopWidth:1, borderColor:colors.border}}>
            <Pressable accessibilityRole="button" accessibilityLabel={t("categoryCount", {category,total:items.length})}
              accessibilityState={{expanded:visible}} onPress={() => setExpanded(previous => {
                const next = new Map(previous); next.set(category, !visible); return next;
              })} style={{padding:12, flexDirection:"row", alignItems:"center", gap:8}}>
              <Icon name={visible ? "ChevronDown" : "ChevronRight"} size={15} color={colors.foregroundMuted} />
              <Text style={{color:colors.foreground, fontWeight:"600", flex:1}}>{category}</Text>
              <Text style={{color:colors.foregroundMuted, fontSize:12}}>{items.length}</Text>
            </Pressable>
            {visible && items.map(role => <Pressable key={role.id} accessibilityRole="radio"
              accessibilityLabel={role.issue ? t("roleUnavailable", {name:role.name,detail:diagnostic(role.issue, locale)}) : role.name}
              accessibilityState={{checked:value===role.id, disabled:!!role.issue}} disabled={!!role.issue}
              onPress={() => choose(role.id)} style={{paddingVertical:10, paddingLeft:35, paddingRight:12,
                flexDirection:"row", alignItems:"center", gap:8,
                opacity:role.issue ? 0.6 : 1, backgroundColor:value===role.id ? colors.surface2 : "transparent"}}>
              <View style={{flex:1, gap:3}}>
                <Text style={{color:colors.foreground, fontSize:14}}>{role.name}</Text>
                <Text style={{color:colors.foregroundMuted, fontSize:12}}>{engineNames[role.engine ?? "codex"]} · {role.model}</Text>
                {!!role.issue && <Text style={{color:colors.statusDanger, fontSize:12}}>{diagnostic(role.issue, locale)}</Text>}
              </View>
              {value===role.id && <Icon name="Check" size={16} color={colors.accent} />}
            </Pressable>)}
          </View>;
        })}
        {!groups.size && <Text accessibilityLiveRegion="polite"
          style={{padding:16, color:colors.foregroundMuted}}>{t("noRoles")}</Text>}
  </>;
  const menu = open && <View testID="robots-lead-options" style={{borderWidth:1,
    borderColor:colors.border, borderRadius:10, backgroundColor:colors.surface0, overflow:"hidden"}}>
    <View style={{flexDirection:"row", alignItems:"center", gap:8, paddingHorizontal:12,
      borderBottomWidth:1, borderColor:colors.border}}>
      <Icon name="Search" size={16} color={colors.foregroundMuted} />
      <TextInput testID="robots-lead-search" accessibilityLabel={t("searchRoles")} placeholder={t("searchRoles")}
        placeholderTextColor={colors.foregroundMuted} value={search} autoFocus autoCorrect={false} autoCapitalize="none"
        onKeyPress={event => {
          if (event.nativeEvent.key === "Escape") {setOpen(false); trigger.current?.focus();}
        }}
        onChangeText={text => {setSearch(text); setExpanded(new Map());}}
        style={{flex:1, minWidth:0, height:42, color:colors.foreground, fontSize:14}} />
      {!!search && <Pressable accessibilityRole="button" accessibilityLabel={t("clear")}
        onPress={() => {setSearch(""); setExpanded(new Map());}} style={{padding:7}}>
        <Icon name="X" size={15} color={colors.foregroundMuted} />
      </Pressable>}
    </View>
    {inline ? options : <ScrollView style={{maxHeight:280}} keyboardShouldPersistTaps="handled">{options}</ScrollView>}
  </View>;
  return <>
    <SettingsRow label={t("lead")}>
      <Pressable ref={trigger} testID="robots-lead-picker" accessibilityRole="button" accessibilityLabel={t("leadLabel", {name:label})}
        accessibilityState={{expanded:open, disabled}} disabled={disabled} onPress={toggle}
        style={{flexDirection:"row", alignItems:"center", gap:8, flexShrink:1, minWidth:0, maxWidth:"100%",
          borderWidth:1, borderColor:colors.border, borderRadius:18, paddingVertical:7, paddingHorizontal:12,
          backgroundColor:colors.surface1, opacity:disabled ? 0.5 : 1}}>
        <Text style={{color:colors.foreground, fontSize:14, flexShrink:1, minWidth:0}}>{label}</Text>
        <Icon name={open ? "ChevronUp" : "ChevronDown"} size={15} color={colors.foregroundMuted} />
      </Pressable>
    </SettingsRow>
    {inline ? menu : open && <RoleDropdown title={t("chooseLead")} anchor={trigger} onClose={() => setOpen(false)}>{menu}</RoleDropdown>}
  </>;
}
