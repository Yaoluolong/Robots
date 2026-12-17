import { useRobotText } from "./messages";
import { useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { useAgent, useAgents, useWorkspace, type PluginWorkspacePanelProps, type PluginWorkspaceRowBadgeItemProps } from "@getpaseo/plugin/client";
import { Icon, ScrollView, WorkspaceRowBadge } from "@getpaseo/plugin/client/ui";
import { engineNames, type Engine } from "../shared/editor";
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

function useBoard({workspaceId,host}:PluginWorkspaceRowBadgeItemProps) {
  const metadata = useWorkspace(workspaceId,w=>w.metadata);
  const lead = metadata?.["robots.leaderAgent"];
  const team = teamSchema.safeParse(metadata?.["robots.team"]).data;
  const leadId = typeof lead==="string" ? lead : "";
  const {rows,invalid} = useMemo(()=>boardTasks(metadata ?? {},leadId),[metadata,leadId]);
  const attention = useAgents({hosts:[host.id],where:a=>a.workspaceId===workspaceId && a.parentAgentId===leadId &&
    (a.status==="error" || a.attentionReason==="permission")});
  const needsInput = new Set(attention.map(ref=>ref.id));

  const buckets:Record<TaskGroup,TaskRow[]> = {attention:[],waiting:[],reported:[]};
  for (const row of rows) buckets[needsInput.has(row.agentId) ? "attention" : row.group].push(row);
  return {metadata,team,leadId,rows,invalid,groups:{all:rows,...buckets}};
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
  const {metadata,team,leadId,rows,invalid,groups} = useBoard(panel);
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
