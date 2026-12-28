import { enforcementLabels, useRobotText } from "./messages";
import { useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRpc, useAgent, useAgents, useWorkspace, type PluginWorkspacePanelProps, type PluginWorkspaceRowBadgeItemProps } from "@getpaseo/plugin/client";
import { Icon, ScrollView, WorkspaceRowBadge } from "@getpaseo/plugin/client/ui";
import { grantView, requestView, type GrantView, type CapabilityRequest } from "../shared/capabilities";
import { capabilityRpc, engineNames, type Engine } from "../shared/editor";
import { teamSchema } from "../shared/team";
import { boardTasks, type TaskGroup, type TaskRow } from "./team-board";

type Panel = PluginWorkspacePanelProps;
const filtersEn = {all:"All",attention:"Needs attention",waiting:"Waiting",reported:"Reported"};
const filters = {all:"全部", attention:"待处理", waiting:"待回报", reported:"已回报"};
type Filter = keyof typeof filters;
const statusesEn = {initializing:"Starting", running:"Running", idle:"Idle", error:"Error", closed:"Closed"};
const statuses = {initializing:"启动中", running:"执行中", idle:"空闲", error:"异常", closed:"已关闭"};

const labelsEn:Record<string,string> = {
  "已接收，待回报": "Accepted, awaiting report",
  "回合完成": "Turn complete",
  "执行失败": "Failed",
  "已取消": "Canceled",
  "回报发送待确认": "Report delivery unconfirmed",
  "回报已排队": "Report queued",
  "已回报": "Reported",
  "创建未确认": "Creation unconfirmed",
  "派发未确认": "Delivery unconfirmed",
  "请先核对成员会话，避免重复派发": "Check the member session before retrying",
  "正在创建": "Creating",
  "正在派发": "Sending"
};
function boardLabel(text:string,zh:boolean) {
  if (zh) return text;
  return labelsEn[text] ?? text.replace(/^待合并 (\d+) 条更新$/, "$1 updates pending");
}

function Session({panel, id, profile, leadId, task}:{
  panel:Panel; id:string; profile:string; leadId:string; task?:TaskRow;
}) {
  const {locale} = useRobotText();
  const zh = locale.startsWith("zh");
  const {theme:{colors}, navigation, workspaceId, host} = panel;
  const agent = useAgent(id,a=>{
    if (a.hostId!==host.id || a.workspaceId!==workspaceId) return null;
    if (task ? a.parentAgentId!==leadId || a.metadata["robots.member"]!==profile ||
        (a.metadata["robots.taskKey"] && a.metadata["robots.taskKey"]!==task.key)
      : a.metadata["robots.lead"]!==profile) return null;
    return {name:a.title, provider:a.provider, model:a.model, status:a.status, permission:a.attentionReason==="permission"};
  });
  const open = !!agent && !!navigation;
  const status = !agent ? (zh ? "会话不可用" : "Session unavailable") : agent.permission ? (zh ? "等待审批" : "Awaiting approval") : (zh ? statuses : statusesEn)[agent.status];
  const color = agent?.status==="error" ? colors.statusDanger : agent?.permission ? colors.statusWarning :
    agent?.status==="running" ? colors.statusSuccess : colors.foregroundMuted;
  const name = agent?.name || profile;
  const title = task && name.endsWith(" · "+task.key) ? name.slice(0,-task.key.length-3) : name;
  const engine = agent && profile.startsWith("robot-native-") ? engineNames[agent.provider as Engine] : "Codex";
  const taskLabel = task && boardLabel(task.label,zh);
  const detail = [task ? task.key : (zh ? "负责人" : "Lead"), agent && engine, agent?.model, task && boardLabel(task.detail,zh)].filter(Boolean).join("  ·  ");
  return <Pressable testID={task ? "robots-task-"+task.key : "robots-leader"}
    accessibilityRole={open ? "button" : "text"} disabled={!open}
    accessibilityLabel={[title,detail,taskLabel,status,open ? (zh ? "打开会话" : "Open session") : ""].filter(Boolean).join("，")}
    onPress={()=>navigation?.openAgent({agentId:id,serverId:host.id})}
    style={({pressed})=>({padding:14, gap:7, borderRadius:12,borderWidth:1,borderColor:colors.border,
      backgroundColor:pressed ? colors.surface2 : colors.surface1})}>
    <View style={{flexDirection:"row",alignItems:"center",gap:8}}>
      <Icon name={task ? "Bot" : "Users"} size={17} color={colors.foregroundMuted} />
      <Text numberOfLines={2} style={{flex:1,color:colors.foreground,fontWeight:"600"}}>{title}</Text>
      <Text style={{color,fontSize:13}}>{status}</Text>
      {open && <Icon name="ChevronRight" size={16} color={colors.foregroundMuted} />}
    </View>
    <View style={{flexDirection:"row",alignItems:"center",flexWrap:"wrap",gap:6}}>
      {!!task && <Text style={{fontSize:13,fontWeight:"600",color:task.group==="attention" ? colors.statusDanger :
        task.group==="reported" ? colors.statusSuccess : colors.foreground}}>{taskLabel}</Text>}
      <Text style={{color:colors.foregroundMuted,fontSize:13,flexShrink:1}}>{detail}</Text>
    </View>
  </Pressable>;
}

const capabilityNames = {
  skills:"capSkills",write_paths:"capWrite",shell_commands:"capShell",web_search:"capWeb",subagents:"capSubagents",mcp_tools:"capMcp",
} as const;
const durations = {once:"capOnce",task:"capTask",session:"capSession"} as const;
function useScopeText() {
  const {t,locale}=useRobotText();
  return (item:Pick<CapabilityRequest,"capability"|"duration"|"scope">)=>
    [t(capabilityNames[item.capability]),t(durations[item.duration]),item.scope.join(locale.startsWith("zh")?"、":", ") || t("capAll")].join(" · ");
}

function ActiveGrants({panel,record}:{panel:Panel;record:GrantView}) {
  const {t}=useRobotText();
  const scopeText=useScopeText();
  const {theme:{colors},workspaceId,host}=panel;
  const rpc=useRpc(capabilityRpc);
  const cache=useQueryClient();
  const agentId=record.agentId;
  const queryKey=["robots-capabilities",host.id,workspaceId,agentId,record.updatedAt];
  const query=useQuery({queryKey,queryFn:()=>rpc({action:"read",workspaceId,agentId}),retry:false,refetchInterval:q=>q.state.data?.grants.length===0?false:5000});
  const revoke=useMutation({mutationFn:(grantId:string)=>rpc({action:"revoke",workspaceId,agentId,grantId}),
    onSuccess:fresh=>cache.setQueryData(queryKey,fresh)});
  const latest=query.data ?? record;
  return <View style={{gap:8}}>
    {(query.error || revoke.error) && <Text style={{color:colors.statusDanger}}>
      {t(revoke.error ? "capFailed" : "capStale")}</Text>}
    {latest.grants.map(g=><View key={g.grantId} style={{gap:6,padding:12,backgroundColor:colors.surface1,borderRadius:10}}>
      <Text style={{color:colors.foreground,fontWeight:"600"}}>{record.taskKey} · {t("capGranted")}</Text>
      <Text style={{color:colors.foregroundMuted}}>{record.engine} · {record.enforcement} · {t(enforcementLabels[record.enforcement])}</Text>
      <Text selectable style={{color:colors.foregroundMuted}}>{scopeText(g)}</Text>
      {!!g.note && <Text style={{color:colors.foregroundMuted}}>{g.note}</Text>}
      <Pressable accessibilityRole="button" accessibilityLabel={t("capRevoke")+" "+scopeText(g)} testID={"revoke-"+g.grantId}
        onPress={()=>revoke.mutate(g.grantId)} disabled={revoke.isPending}
        style={{alignSelf:"flex-start",paddingVertical:10,paddingHorizontal:12,borderWidth:1,borderColor:colors.border,borderRadius:8}}>
        <Text style={{color:colors.statusDanger}}>{t(revoke.isPending && revoke.variables===g.grantId?"capRevoking":"capRevoke")}</Text>
      </Pressable>
    </View>)}
  </View>;
}

function useBoard({workspaceId,host}:PluginWorkspaceRowBadgeItemProps) {
  const metadata = useWorkspace(workspaceId,w=>w.metadata);
  const lead = metadata?.["robots.leaderAgent"];
  const team = teamSchema.safeParse(metadata?.["robots.team"]).data;
  const leadId = typeof lead==="string" ? lead : "";
  const {rows,invalid} = useMemo(()=>boardTasks(metadata ?? {},leadId),[metadata,leadId]);
  const attention = useAgents({hosts:[host.id],where:a=>a.workspaceId===workspaceId && a.parentAgentId===leadId &&
    (a.status==="error" || a.attentionReason==="permission")});
  const needsInput = new Set(attention.map(ref=>ref.id));
  const pending:CapabilityRequest[]=[], decisions:CapabilityRequest[]=[], grants:GrantView[]=[];
  for (const [key,raw] of Object.entries(metadata ?? {})) {
    if (!key.startsWith("robots.capreq.") && !key.startsWith("robots.capgrant.")) continue;
    const request=key.startsWith("robots.capreq.");
    const data=(request?requestView:grantView).safeParse(raw).data;
    if (!data || data.workspaceId!==workspaceId || data.leadId!==leadId ||
        !rows.some(row=>row.agentId===data.agentId && row.profile===data.roleId && row.key===data.taskKey)) continue;
    if ("status" in data && key==="robots.capreq."+data.requestId) {
      if (data.status==="pending") {pending.push(data);needsInput.add(data.agentId);}
      else decisions.push(data);
    }
    if ("grants" in data && key==="robots.capgrant."+data.agentId && data.grants.length) grants.push(data);
  }

  const buckets:Record<TaskGroup,TaskRow[]> = {attention:[],waiting:[],reported:[]};
  for (const row of rows) buckets[needsInput.has(row.agentId) ? "attention" : row.group].push(row);
  return {metadata,team,leadId,rows,invalid,pending,decisions,grants,groups:{all:rows,...buckets}};
}

function ActiveBadge(props:PluginWorkspaceRowBadgeItemProps) {
  const {locale}=useRobotText();
  const zh=locale.startsWith("zh");
  const {groups,invalid} = useBoard(props);
  const count = groups.attention.length;
  if (count || invalid) return <WorkspaceRowBadge icon="CircleAlert" tone="warning"
    label={count ? count+(zh ? " 待处理" : " need attention") : (zh ? "记录异常" : "Invalid record")} />;
  if (groups.waiting.length) return <WorkspaceRowBadge icon="Users" label={groups.waiting.length+(zh ? " 待回报" : " waiting")} />;
  return null;
}

export function TeamBadge(props:PluginWorkspaceRowBadgeItemProps) {
  const active = useWorkspace(props.workspaceId,w=>!!w.metadata["robots.leaderAgent"]);
  return active ? <ActiveBadge {...props} /> : null;
}

export function TeamBoard(panel:Panel) {
  const {t,locale}=useRobotText();
  const zh=locale.startsWith("zh");
  const {theme:{colors},layout} = panel;
  const scopeText=useScopeText();
  const {metadata,team,leadId,rows,invalid,pending,decisions,grants,groups} = useBoard(panel);
  const [showHistory,setShowHistory] = useState(false);
  const [filter,setFilter] = useState<Filter>("all");
  const names = metadata?.["robots.memberNames"];
  const roster = team?.members?.map(id=>{
    const name = names && typeof names==="object" && !Array.isArray(names) ? names[id] : null;
    return typeof name==="string" ? name : id;
  });
  const muted = {color:colors.foregroundMuted,fontSize:13};
  return <ScrollView testID="robots-team-board" style={{flex:1,backgroundColor:colors.surface0}}
    contentContainerStyle={{padding:layout.compact ? 12 : 20,gap:12}}>
    <Text style={{fontSize:18,color:colors.foreground,fontWeight:"600"}}>{t("team")}</Text>
    {!metadata ? <Text style={muted}>{zh ? "正在读取工作区…" : "Loading workspace…"}</Text> :
      !team ? <Text style={muted}>{metadata["robots.team"] ? (zh ? "团队配置异常，请核对工作区的成员设置。" : "Invalid team settings. Check the workspace members.") :
        (zh ? "这是普通工作区。新建工作区时，在「Robots 团队」中选择负责人即可启用派工。" : "Select a lead under Robots team when creating a workspace to enable delegation.")}</Text> : <>
      <Text style={muted}>{!team.members ? (zh ? "负责人从同分类、同提供方的可用角色中选人" : "The lead chooses roles from the same category and provider.") :
        !team.members.length ? (zh ? "仅负责人工作" : "Lead only") : (zh ? "指定成员（"+team.members.length+"）  " : "Selected members ("+team.members.length+")  ")+roster?.join(zh ? "、" : ", ")}</Text>
      {leadId ? <Session panel={panel} id={leadId} profile={team.lead} leadId={leadId} /> :
        <Text style={muted}>{zh ? "等待负责人会话就绪" : "Waiting for the lead session"}</Text>}
      {!!(pending.length || grants.length) && <Text style={{color:colors.foreground,fontWeight:"600"}}>{t("capTitle")}</Text>}
      {pending.map(r=><View key={r.requestId} testID={"request-"+r.requestId}
        style={{gap:6,padding:12,backgroundColor:colors.surface1,borderRadius:10}}>
        <Text style={{color:colors.statusWarning,fontWeight:"600"}}>{r.taskKey} · {t("capPending")}</Text>
        <Text style={muted}>{r.engine} · {r.enforcement} · {t(enforcementLabels[r.enforcement])}</Text>
        <Text selectable style={{color:colors.foreground}}>{scopeText(r)}</Text>
        <Text selectable style={muted}>{r.reason}</Text>
        <Text selectable style={muted}>{r.requestId}</Text>
        <Pressable accessibilityRole="button" disabled={!panel.navigation} style={{paddingVertical:10}}
          onPress={()=>panel.navigation?.openAgent({agentId:leadId,serverId:panel.host.id})}>
          <Text style={{color:colors.foreground}}>{t("capReview")}</Text>
        </Pressable>
      </View>)}
      {grants.map(g=><ActiveGrants key={g.agentId} panel={panel} record={g} />)}
      {!!decisions.length && <View testID="robots-capability-history" style={{gap:8}}>
        <Pressable accessibilityRole="button" accessibilityState={{expanded:showHistory}}
          onPress={()=>setShowHistory(!showHistory)} style={{paddingVertical:10}}>
          <Text style={{color:colors.foreground,fontWeight:"600"}}>{t(showHistory?"capHide":"capShow",{count:decisions.length})}</Text>
        </Pressable>
        {showHistory && decisions.sort((a,b)=>(b.decidedAt??"").localeCompare(a.decidedAt??"")).map(r=>
          <View key={r.requestId} style={{gap:4,borderLeftWidth:2,borderColor:colors.border,paddingLeft:10}}>
            <Text style={{color:colors.foreground}}>{r.taskKey} · {t(r.status==="approved"?"capApproved":"capDenied")} · {r.engine}</Text>
            <Text selectable style={muted}>{scopeText({...r,scope:r.approvedScope??r.scope,duration:r.approvedDuration??r.duration})}</Text>
            {!!r.note && <Text selectable style={muted}>{r.note}</Text>}
            <Text selectable style={muted}>{r.decidedAt} · {r.requestId}</Text>
          </View>)}
        {showHistory && <Text style={muted}>{t("capHistoryHint")}</Text>}
      </View>}
      <View accessibilityRole="tablist" style={{flexDirection:"row",flexWrap:"wrap",gap:6,marginTop:6}}>
        {(Object.keys(filters) as Filter[]).map(key=><Pressable key={key} accessibilityRole="tab"
          accessibilityState={{selected:key===filter}} onPress={()=>setFilter(key)}
          style={{paddingVertical:7,paddingHorizontal:10,borderRadius:16,
            backgroundColor:key===filter ? colors.accent : colors.surface1}}>
          <Text style={{fontSize:13,color:key===filter ? colors.accentForeground : colors.foreground}}>
            {(zh ? filters : filtersEn)[key]} {groups[key].length}
          </Text>
        </Pressable>)}
      </View>
      {!!invalid && <Text style={{color:colors.statusWarning}}>{zh ? "有 "+invalid+" 条记录无法解析，请核对会话。" : "Unreadable records: "+invalid+". Check the sessions."}</Text>}
      {groups[filter].map(row=><Session key={row.key} task={row} panel={panel}
        id={row.agentId} profile={row.profile} leadId={leadId} />)}
      {!groups[filter].length && <Text style={muted}>{rows.length ? (zh ? "当前筛选下没有任务" : "No tasks match this filter.") :
        (zh ? "暂无派工记录。负责人派发任务后，这里会显示成员会话和回报状态。" : "Member sessions and reports will appear here when the lead assigns work.")}</Text>}
    </>}
  </ScrollView>;
}
