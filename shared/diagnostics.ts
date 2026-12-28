// Python helpers and older daemons return these messages over the editor RPC.
// Match whole diagnostics so paths, identifiers and user-written content stay intact.
const english: Record<string, string> = {
  "仅原生角色支持这些字段": "These fields apply only to native roles.",
  "仅原生角色支持此护栏配置": "Only native roles can use this guardrail setting.",
  "仅原生角色支持独立职责摘要": "Only native roles can have separate responsibility summaries.",
  "默认成员不能是负责人本人": "The lead cannot be a default member.",
  "同一负责人的默认成员不能重复": "A lead cannot have duplicate default members.",
  "职责摘要最多 400 字": "Limit responsibilities to 400 characters.",
  "仅允许工作区相对路径，禁止 ..、多层通配符和受保护目录": "Use workspace-relative paths. Parent traversal, recursive wildcards and protected directories are blocked.",
  "仅允许单条安全只读命令，禁止拼接、重定向和解释器": "Enter a single read-only command. Chaining, redirection and interpreters are blocked.",
  "请用 server:tool 或 server:*，不可授予控制面": "Use server:tool or server:*. Control tools are blocked.",
  "范围重复": "Remove duplicate entries.",
  "授权范围无效或触及系统保护项": "The grant scope is invalid or includes protected items.",
  "申请范围无效或触及系统保护项": "The request scope is invalid or includes protected items.",
  "范围为空、过长或包含控制字符": "A scope entry is empty, too long or contains control characters.",
  "写入范围只支持相对路径和单层 * 或 ?": "Use relative paths and single-level * or ? wildcards.",
  "禁止绝对路径、隐藏文件、启动配置和受保护目录": "Absolute paths, hidden files, startup settings and protected directories are blocked.",
  "不可授予启动脚本或解释器代码写权限": "Write access to startup scripts and interpreter code is blocked.",
  "禁止拼接、重定向、变量与命令替换": "Chaining, redirection, variables and command substitution are blocked.",
  "命令引号不完整": "Unbalanced quotes in command.",
  "禁止路径逃逸或未知命令参数": "A path escaped the workspace or a command argument is unsupported.",
  "禁止访问配置或越界路径": "Configuration files and paths outside the workspace are blocked.",
  "仅允许 motion 的只读子命令": "Only read-only motion subcommands are allowed.",
  "项目名必须为单个目录名": "Use a single directory name for the project.",
  "不支持此 motion 参数": "Unsupported motion argument.",
  "该程序可以绕过文件、网络或命令限制，禁止授权": "This program can bypass file, network or command restrictions.",
  "仅支持简单参数": "Only simple arguments are supported.",
  "能力或范围数量无效": "Invalid capability or number of scope entries.",
  "范围类型无效或重复": "Invalid or duplicate scope entry.",
  "仅可使用技能名称或已验证的来源 ID": "Enter a skill name or a verified source ID.",
  "MCP 应为 server:tool 或 server:*，不可授予控制面": "Use server:tool or server:*. Control tools are blocked.",
  "不可授予执行任意脚本的工作流或未知子代理工具": "Script workflows and unknown subagent tools are blocked.",
  "搜索词过长": "The search query is too long.",
  "护栏配置字段不完整或模式无效": "Missing guardrail settings or invalid mode.",
  "护栏开关必须是布尔值": "Guardrail switches require boolean values.",
  "没有已绑定的团队负责人": "No lead is bound to this team.",
  "该成员尚未加载授权入口，请使用新 key 重新派工": "This member lacks the grant tool. Assign a new task key.",
  "无法安全操作运行时授权，已拒绝操作": "Runtime grants could not be checked safely. Operation denied.",
  "运行时授权响应无效": "Invalid runtime grant response.",
  "审批项重复": "Each request can appear only once per decision.",
  "该成员已不在当前可授权名单中": "The member is no longer eligible for grants.",
  "申请不属于当前团队": "This request belongs to a different team.",
  "申请已处理": "The request was already decided.",
  "申请已经处理": "The request was already decided.",
  "申请后可信来源已变化": "The trusted source changed after the request.",
  "任务已结束": "The task has ended.",
  "会话已关闭": "The session is closed.",
  "未找到有效的授权": "No active grant was found.",
  "审批不能扩大申请范围或延长有效期": "A decision cannot expand the requested scope or extend its duration.",
  "申请范围不可为空": "Provide a nonempty scope.",
  "授权有效期无效": "Invalid grant duration.",
  "未找到已核实的申请": "No verified request was found.",
  "仅可管理当前主负责人的受管成员": "Only managed members of this lead are eligible.",
  "不支持此提供方": "Unsupported provider.",
  "更换提供方请新建角色": "Create a new role to change providers.",
  "原生角色文件必须由当前用户控制": "The current user must control the native role file.",
  "原生角色配置格式无效": "Invalid native role file.",
  "原生角色 ID 无效或冲突": "Invalid or conflicting native role ID.",
  "原生角色配置包含无效字段": "Invalid native role fields.",
  "原生角色使用提供方权限，不能设置 Codex 白名单": "Native roles use provider permissions and cannot use Codex grants.",
  "请先修复 Codex 启动配置": "Check the Codex launcher settings.",
  "创建 Codex 角色需要先安装 Codex CLI": "Install the Codex CLI to create a Codex role.",
  "模型不支持已选思考强度，请重新选择": "Choose a reasoning effort supported by this model.",

  "已有受管角色记录但策略缺失，请恢复原 policy.json": "Managed roles already exist. Restore the original policy.json.",
  "Paseo 主机的 PATH 中缺少 Codex CLI": "Codex CLI is missing from the Paseo host’s PATH.",
  "配置已写入；主机重载失败。恢复连接后重新载入 Robots 可重试": "Configuration saved. The host reload failed. Reconnect and reload Robots.",
  "来源缺少有效的 SKILL.md 名称": "The source has no valid SKILL.md name.",
  "当前启动定义无法校验，请检查命令是否为可执行文件的绝对路径": "Could not verify the launch command. Use the absolute path of an executable.",
  "来源中已停用此服务器，或包含受管会话不支持的配置字段": "The source disables this server or contains fields unsupported by managed sessions.",
  "来源已变更、缺失或格式不受支持": "The source has changed, is missing or uses an unsupported format.",
  "角色策略文件必须由当前用户控制": "The current user must control the role policy file.",
  "无法编辑此策略版本": "This policy version cannot be edited.",
  "请输入来源文件的真实绝对路径": "Enter the absolute, resolved path of the source file.",
  "来源文件超过 8 MiB": "The source file exceeds 8 MiB.",
  "Skill 来源必须是 SKILL.md": "Select a SKILL.md file for the Skill source.",
  "请选择 TOML 或 JSON 来源": "Select a TOML or JSON source file.",
  "来源校验失败，请核对文件、服务器名称和定义": "Source verification failed. Check the file, server name and definition.",
  "授权项不在当前可信来源目录内": "The permission is missing from the trusted source catalog.",
  "Skill 不支持工具选择": "Tool selection is unavailable for Skills.",
  "同名 Skill 只能选择一个来源": "Choose only one source for each Skill name.",
  "同名 MCP 只能选择一个来源": "Choose only one source for each MCP server name.",
  "工具超出该来源的范围": "The tool is outside this source’s allowed scope.",
  "角色不存在或尚未绑定启动入口": "The role is missing or its launcher has not been bound.",
  "角色标识冲突，请重试": "A role already uses this identifier. Try again.",
  "名称、分类、模型或提示词无效": "Check the name, category, model and system prompt.",
  "思考强度 ID 无效": "Invalid reasoning effort ID.",
  "尚未准备角色策略，请先运行安装器的 prepare 和 bind": "Role policy is unavailable. Run the installer’s prepare and bind steps.",
  "配置已由其他窗口修改，请重新载入后再保存": "Another window changed the configuration. Reload before saving.",
  "未知操作": "Unknown operation.",
  "角色与 provider 的绑定不唯一或缺失": "The role’s provider binding is missing or ambiguous.",
  "角色启动入口与受管策略不匹配": "The role’s launcher does not match the managed policy.",
  "角色启动解释器不存在或不可执行": "The launcher interpreter is missing or cannot be executed.",
  "角色启动器文件缺失": "The role’s launcher file is missing.",
  "角色模型 ID 缺失或格式无效": "The role’s model ID is missing or invalid.",
  "角色配置缺失或格式无效，请检查该主机的 Robots 安装": "The role configuration is missing or invalid. Check the Robots installation on this host.",
  "角色配置校验未完成": "Role verification did not finish.",
  "负责人设置尚未就绪，请重试": "The lead’s settings are not ready. Try again.",
  "无法核对角色配置，请打开 Robots 检查主机安装。": "Could not verify role settings. Open Robots and check the host installation.",
  "无法运行角色编辑器，请检查该主机的插件安装。": "Could not start the role editor. Check the plugin installation on this host.",
  "角色编辑器返回了无效结果。": "The role editor returned an invalid response.",
  "Robots 无法确认当前主机目录，请核对 daemon 的 PASEO_HOME。": "Robots could not verify the host directory. Check the daemon’s PASEO_HOME.",
  "Robots 无法确认已安装插件的来源目录。": "Robots could not verify the installed plugin’s source directory.",
  "Robots 安装目录的插件标识不匹配。": "The installed plugin ID does not match Robots.",
  "请在 Paseo 主机安装 Python 3.11 或更高版本，并让 daemon 可以运行 python3。": "Install Python 3.11 or newer on the Paseo host and make python3 available to the daemon.",
  "成员会话绑定不匹配或已归档；请检查成员配置，使用新 key 另建任务": "The member binding changed or the session was archived. Check the member and assign a new task key.",
  "同一任务 key 匹配多个成员会话，请核对后重试": "Several member sessions match the task key. Check the binding before retrying.",
  "无法完整核对已有成员任务；未创建或派发，请稍后重试": "Could not verify existing assignments. Retry later.",
  "同一 key 已绑定其他成员 profile，请沿用原成员或使用新 key": "The key belongs to another member. Keep that member or choose a new key.",
  "任务重试记录已满，请使用新 key 分配后续任务": "The retry history is full. Use a new key for the next assignment.",
  "同一派发回合的任务内容已变化，请创建新的负责人回合": "The task changed in the same dispatch turn. Start a new lead turn.",
  "原成员会话已缺失，请使用新 key 重新分配任务": "The original member session is missing. Reassign with a new key.",
  "成员 provider 已变更，请使用新 key 分配任务": "The member provider changed. Assign a new task key.",
  "创建返回的成员会话标识不匹配": "The new member session has an unexpected ID."
};

const origins: Record<string,string> = {
  "Codex 全局": "Codex global",
  "Codex 内置": "Codex built-in",
  "用户全局": "User-wide",
  "系统全局": "System-wide",
  "固定插件快照": "Pinned plugin snapshot",
  "已登记": "Registered",
};

export function sourceOrigin(name:string, locale:string):string {
  return !locale.startsWith("zh") && Object.hasOwn(origins, name) ? origins[name] : name;
}

export function diagnostic(input: string, locale: string): string {
  const chinese = locale.toLowerCase().startsWith("zh");
  if (!input) return input;
  const message = input.replace(/^Error: /, "");
  // The Paseo transport appends its request type and code to handler errors.
  const rpc = message.match(/^Request failed: ([\s\S]+?) requestType=(\S+) code=(\S+)$/);
  if (rpc) return diagnostic(rpc[1], locale) + " [" + rpc[2] + ", " + rpc[3] + "]";
  if (message.startsWith("Request failed: ")) return diagnostic(message.slice("Request failed: ".length), locale);
  if (!chinese && Object.hasOwn(english, message)) return english[message];
  if (chinese) {
    for (const [pattern, translated] of [
      [/^Unknown or unavailable provider: (.+)$/, "未知或不可用的 provider：$1"],
      [/^source digest mismatch: (.+)$/, "来源文件的摘要不匹配：$1"],
      [/^cannot read pinned source: (.+)$/, "无法读取已固定的来源文件：$1"],
      [/^different installed program; review update: (.+)$/, "已安装文件有其他修改，请核对后再升级：$1"],
      [/^mutable plugin cache source; use a fixed skill snapshot: (.+)$/, "请使用固定的技能快照，此插件缓存可能变化：$1"],
    ] as const) {
      if (pattern.test(message)) return message.replace(pattern, translated);
    }
    for (const prefix of ["Robots 主机初始化失败。", "角色配置校验失败：", "负责人配置不可用：", "无法同步负责人设置："]) {
      if (message.startsWith(prefix)) return prefix + diagnostic(message.slice(prefix.length), locale);
    }
    return message;
  }
  const templates: [RegExp, string][] = [
    [/^请先在 Paseo 启用 (.+)$/, "Enable $1 in Paseo."],
    [/^(.+) 已绑定其他提供方$/, "$1 is bound to a different provider."],
    [/^(.+) 暂不可用，请检查 Paseo 提供方设置、安装和登录状态$/, "$1 is unavailable. Check installation, sign-in and provider settings in Paseo."],
    [/^提供方未列出模型 (.+)，请重新选择$/, "The provider does not list $1. Choose another model."],
    [/^配置已变化，请重新载入：(.+)$/, "Configuration changed. Reload: $1"],
    [/^无法读取或保存角色配置，请检查策略和来源文件（(.+)）$/, "Could not read or save the role. Check the policy and source files ($1)."],
    [/^请移除或重新登记已失效的来源：(.+)$/, "Remove or re-register the invalid source: $1"],
    [/^无法完整读取来源：(.+)$/, "Could not fully read source: $1"],
    [/^无法确定已安装版本：(.+)$/, "Could not determine the installed version of $1"],
    [/^无法解析插件 (.+) 的 (.+) 来源$/, "Could not resolve $2 sources for plugin $1"],
    [/^技能 (.+) 来源失效，请核对文件及授权$/, "Skill $1 has an invalid source. Check the file and grant."],
    [/^MCP (.+) 来源已变更、缺失或不可用，请核对来源授权$/, "The source for MCP server $1 has changed or is unavailable. Check the grant."],
    [/^上次派发 (.+) 结果未确认，请先核对消息是否已被接受；重试须使用原任务内容$/, "Delivery of $1 is unconfirmed. Check its receipt and retry with the original task."],
  ];
  for (const [pattern, replacement] of templates) {
    if (pattern.test(message)) return message.replace(pattern, replacement);
  }
  const dispatch = message.match(/^任务 ([^，]+)，成员 ([^，]+)，派发 ([^：]+)：(.+)$/s);
  if (dispatch) return `Task ${dispatch[1]}, member ${dispatch[2]}, dispatch ${dispatch[3]}: ${diagnostic(dispatch[4], locale)}`;
  for (const [prefix, translated] of [
    ["Robots 主机初始化失败。", "Robots host setup failed. "],
    ["负责人配置不可用：", "Team lead configuration unavailable: "],
    ["无法同步负责人设置：", "Could not apply team lead settings: "],
    ["角色配置校验失败：", "Role verification failed: "],
  ]) {
    if (message.startsWith(prefix)) return translated + diagnostic(message.slice(prefix.length), locale);
  }
  return message;
}
