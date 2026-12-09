import { Fragment, useState } from "react";
import { SettingsAction, SettingsCard, SettingsInput, SettingsRow, SettingsSection, SettingsSwitch } from "@getpaseo/plugin/client/ui";
import type { EditorState, Grant } from "../shared/editor";

type Source = EditorState["options"][number];

function normalize(text: string) {
  return text.normalize("NFKC").toLowerCase();
}

// Prefer literal matches; otherwise accept letters in order (e.g. "ndrp" for "node_repl").
function score(term: string, text: string) {
  const value = normalize(text);
  if (value === term) return 0;
  const exact = value.indexOf(term);
  if (exact >= 0) return 1 + exact / (value.length + 1);
  let end = -1;
  let first = -1;
  for (const letter of term) {
    end = value.indexOf(letter, end + 1);
    if (end < 0) return Infinity;
    if (first < 0) first = end;
  }
  return 3 + (end - first + 1 - term.length) / (end - first + 1);
}

function matches(options: Source[], query: string) {
  const terms = normalize(query).trim().split(/\s+/).filter(Boolean);
  if (!terms.length) return options;
  return options.map(item => {
    const fields = [item.name, item.origin ?? "", ...item.tools];
    const rank = terms.reduce((sum, term) => sum + Math.min(
      ...fields.map((field, i) => score(term, field) + (i === 0 ? 0 : 2)),
      normalize(item.path).includes(term) ? 7 : Infinity
    ), 0);
    return {item, rank};
  }).filter(hit => Number.isFinite(hit.rank)).sort((a,b) => a.rank-b.rank).map(hit => hit.item);
}

export function GrantSection({kind, options, grants, saved, busy, showDetails, update}: {
  kind:"skill" | "mcp"; options:Source[]; grants:Grant[]; saved:Grant[]; busy:boolean; showDetails:boolean;
  update:(id:string, grant:Grant|null)=>void;
}) {
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(false);
  const label = kind === "skill" ? "Skills" : "MCP";
  const items = options.filter(item => item.kind === kind);
  const filtered = matches(items, query);
  const selected = new Map(grants.map(g => [g.id, g]));
  const names = new Map<string,number>();
  for (const item of items) names.set(item.name, (names.get(item.name) ?? 0) + 1);
  return <SettingsSection title={kind === "skill" ? "技能 Skills" : "MCP 服务器"}><SettingsCard>
    <SettingsAction label={`已选 ${items.filter(item => selected.has(item.id)).length} · ${query.trim() ? "匹配" : "共"} ${filtered.length} 项`}
      actionLabel={(expanded ? "收起 " : "展开 ") + label} onPress={() => setExpanded(!expanded)} />
    <SettingsInput label={"搜索 " + label} placeholder="名称缩写、工具、来源或路径"
      initialValue={query} onChangeText={text => {setQuery(text); if (text.trim()) setExpanded(true);}} />
    {expanded && !filtered.length && <SettingsRow label={query.trim() ? "无匹配结果" : "暂无候选来源"} />}
    {expanded && filtered.map(item => {
      const grant = selected.get(item.id);
      const tools = item.tools.length ? item.tools : (saved.find(g => g.id === item.id)?.tools ?? []);
      const summary = kind === "mcp" ? (item.tools.length ? "来源限定 " + item.tools.length + " 个工具" : "服务器级授权") : "";
      return <Fragment key={item.id}>
        <SettingsSwitch label={item.name} error={item.error}
          hint={[item.origin, summary, (showDetails || names.get(item.name)! > 1) ? item.path : "", showDetails ? "SHA-256 " + item.digest : ""].filter(Boolean).join(" · ")}
          value={!!grant} disabled={busy || (!!item.error && !grant)}
          onValueChange={on => update(item.id, on ? {id:item.id, tools:null} : null)} />
        {grant && tools.map(tool => {
          const enabled = grant.tools ?? tools;
          return <SettingsSwitch key={tool} label={tool} hint={item.name} value={enabled.includes(tool)}
            disabled={busy || !!item.error}
            onValueChange={on => {
              const next = on ? [...enabled, tool] : enabled.filter(t => t !== tool);
              update(item.id, next.length ? {id:item.id, tools:item.tools.length && next.length === tools.length ? null : next} : null);
            }} />;
        })}
      </Fragment>;
    })}
  </SettingsCard></SettingsSection>;
}
