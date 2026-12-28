# Robots for Paseo

![Robots for Paseo 封面](assets/robots-cover.png)

[English](README.md) · 简体中文

**在 [Paseo](https://paseo.sh/) 中组建真正按项目隔离的 Agent Team。**

多数多智能体方案把本机所有全局 Skill、MCP 服务和读写/命令权限混在同一个共享池里——结果写手可能误改项目配置、审稿人顺手联网偏离原文、游戏开发项目意外暴露 SaaS 或交易 MCP。

**Robots** 让你可以用 **Codex、Antigravity、Claude Code、GitHub Copilot、OpenCode 和 Pi** 按**项目工作区、团队分类与岗位最小权限**隔离组队。每个角色只拿自己岗位必需的 Skill、MCP 工具、写入路径和只读命令；遇到确实超出边界的任务时，成员不能自行越权，而是向工作区主负责人发起临时能力申请，由主负责人按需审批、缩窄范围并自动回收。

[为什么强调按项目隔离](#为什么是真正按项目隔离的-agent-team) · [组建团队](#组建团队) · [权限与护栏](#管理角色与权限) · [临时能力申请](#申请审批和吊销) · [手动安装](#手动安装与验证) · [下载安装包](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.0) · [验收记录](docs/acceptance.md)

## 为什么是真正按项目隔离的 Agent Team？

Robots 不只靠系统提示词“口头约定分工”，而是在四个层面落实真实隔离：

| 隔离层级 | 解决什么问题 | Robots 的代码级落地方案 |
| --- | --- | --- |
| **1. 项目与工作区隔离** | 不同项目各自拥有独立的团队分类、负责人、成员名单、派工回执与审批记录，互不串台，也不影响普通非 Robots 会话。 | 工作区元数据（`robots.team`、`robots.leaderAgent`、`robots.task.*`、`robots.report.*`）把每次派工、回报与授权严格绑定到 `(workspaceId, leadId, memberId, roleId, taskKey)`；普通会话不注入任何启动包装器。 |
| **2. 岗位最小权限隔离** | 成员只看得见、调得到自己岗位获准的能力，消除全局 MCP / Skill 泄露和越界改文件。 | **Codex**：独立启动器 + `policy.json`（默认空白名单、按真实路径与 SHA-256 固定 Skill 和 MCP 工具子集）。**Antigravity / Claude Code**：按会话注入 `launchWrap` + 隔离 `PreToolUse` 钩子，逐次校验写入路径、只读命令、联网搜索、子代理与只读 MCP。**Copilot / OpenCode / Pi**：`permission-gate` 校验 `agent.permission.before`。 |
| **3. 超护栏按需申请，不僵化** | 严格隔离不等于把任务卡死——确有超出基础护栏的需求时，走受控审批而不是放开永久全权。 | 全六引擎统一协议（`robots-capability-request` → `robots-capability-decision` / `robots-task.grants`），权威状态存于主机私密文件 `runtime-grants/<agentId>.json`（`0700`/`0600`），支持主负责人缩窄范围、`once` / `task` / `session` 自动过期与看板一键吊销。 |
| **4. 不可逾越的系统红线** | 即便工作区主负责人也无法通过协议破坏主机与插件安全边界。 | 路径规范化拒绝 `..`、符号链接、硬链接和保留目录；命令按 argv 词法校验（禁止拼接、重定向、解释器绕过）；主机配置、角色策略、钩子配置、运行时授权目录与插件源码永久不可转授修改。 |

```mermaid
flowchart LR
  User["项目目标（工作区 A）"] --> Lead["工作区主负责人（如 Codex）"]
  Lead -->|"robots-task（可附预授权）"| M1["Codex 成员（codex-launcher：SHA-256 技能与 MCP）"]
  Lead -->|"robots-task"| M2["Antigravity / Claude 成员（hard-hook：PreToolUse 拦截）"]
  Lead -->|"robots-task"| M3["Copilot / OpenCode / Pi 成员（permission-gate）"]
  M2 -.->|"越界被拒 -> robots-capability-request"| Lead
  Lead -.->|"批准 / 缩窄 / 拒绝 -> runtime-grants"| M2
  M1 --> Board["工作区团队看板（回执、回报与一键吊销）"]
  M2 --> Board
  M3 --> Board
```

### 场景示例：同一台主机并行运行多支互不干扰的项目团队

在同一台 Paseo 主机上，你可以按项目分类维护多支完全隔离的 Agent Team：

- **视频制作团队**：Codex 编导（拥有只读项目调度 MCP）+ Antigravity Gemini 编剧（硬护栏锁定仅可写 `projects/*/narration-draft.md`，禁联网、禁子代理）+ Antigravity Gemini 独立审稿人（独立会话，仅可写 `projects/*/reviews/*.notes.md`）+ Codex 视觉、剪辑、音乐与按需启用的调研员，各自只挂载岗位所需技能与只读工具。
- **游戏开发 / SaaS 开发团队**：各自独立的分类与构建、测试、浏览器调试白名单——游戏或 SaaS 的 MCP 与 Skill 绝不会泄露进视频制作角色的上下文。

## 组建团队

1. 打开 **Robots → 新建角色**，选择提供方、模型和思考强度，填写**分类**（即项目团队边界）与职责，并按需配置白名单或硬护栏。已有角色的提供方固定，更换时请新建角色。
2. 将同一项目的协作角色放入同一分类。自动选人只限同分类、同提供方；开启 **指定成员** 可组建跨提供方固定团队（例如让 Codex 负责人把执笔与独立审稿交给两位 Antigravity 成员，或让 Claude Code 负责人派工给 Codex 与 OpenCode）。还可以在负责人设置中保存默认跨提供方成员，新建工作区时自动带入且不影响其他工作区；清空勾选后仅负责人工作。
3. 在首条消息写明目标和验收条件。负责人每批最多并行派发 **4 个独立任务**。成员共享当前工作区目录，修改同一文件的任务建议依次安排。
4. 打开 **Robots 团队** 面板，或在命令中心搜索 **Robots · 团队任务**。按待处理、待回报和已回报筛选，查看待审批的能力申请与活跃临时授权，一键吊销或点击卡片直达成员会话。会话空闲不能证明已收到回报。

请在派工前核对[各引擎的权限边界](#管理角色与权限)。角色职责、任务、申请理由、审批结果、回报及工具输出可能发送给所选服务。

## 界面截图

[![新建角色时选择 Claude Code](assets/robots.zh-CN.png)](assets/robots.zh-CN.png)

上图为 v1.10.0 的角色创建示例。v1.11.0 新增原生角色护栏配置与团队看板的临时授权审批、使用记录和一键吊销功能。下方的[角色列表](assets/role-management.zh-CN.png)、团队组建和任务看板截图来自 1.8.0 的接星星游戏示例（任务回复由本地模拟生成）。点击图片查看原图。

| 团队组建 | 任务看板 |
| --- | --- |
| [![选定制作人、关卡策划和测试工程师](assets/team-setup.zh-CN.png)](assets/team-setup.zh-CN.png) | [![一项待回报，一项已回报](assets/task-board.zh-CN.png)](assets/task-board.zh-CN.png) |

## 核心特点

- **按工作区绑定团队，项目间零串台。** 每个工作区独立绑定负责人、固定成员名单、派工回执和授权状态；单次调整不会影响负责人默认名单或其他项目。
- **Codex 岗位级白名单隔离，同时保留原生会话。** 新建受管 Codex 角色从空白名单起步，按真实路径与 SHA-256 校验受信 Skill 和 MCP 工具子集，同名来源不可冒替；新建与恢复会话前均重新核验，继续使用主机 Codex CLI、app-server 与原有登录。
- **Antigravity 与 Claude Code 隔离硬护栏。** 开启护栏的受管会话通过独立 `launchWrap` 加载私有 `PreToolUse` 钩子（`agy` 走独立 `--gemini-dir`，`claude` 走独立 `--settings` 与 `--strict-mcp-config`），遇到未知工具、配置冲突、授权损坏或钩子异常一律默认拒绝，且普通非 Robots 会话完全不受影响。
- **全六引擎统一的动态能力申请与主负责人分配。** 任何受管成员越界时可向主负责人申请最小临时权限，主负责人可批准、缩窄范围/期限、拒绝或在派工时预分配，支持按次/按任务/按会话自动回收与看板实时吊销。
- **可靠派工、合并回报与双语界面。** 每批最多 4 项并行任务，持久化回执与去重合并回报可跨越插件热重载；界面、配置诊断与团队通知跟随 Paseo 语言设置自动切换 English / 简体中文。

## 管理角色与权限

| 提供方 | 执行层级 | Robots 检查范围 |
| --- | --- | --- |
| **Codex** | `codex-launcher` | 校验 `policy.json` 中的角色绑定、Skill 与 MCP 工具子集（SHA-256 固定）。新建角色默认空白名单。 |
| **Antigravity、Claude Code** | `hard-hook` | 受管会话执行工具前通过独立 `launchWrap` + `PreToolUse` 钩子硬检查。已验证 `agy 1.6.4`、`Claude Code 2.1.197`；未验证版本会阻止受控启动。 |
| **GitHub Copilot、OpenCode、Pi** | `permission-gate` | 校验提供方提交给 Paseo 的 `agent.permission.before` 权限请求；提供方未上报审批即直接执行的操作不在覆盖范围内。 |

### 启用原生护栏

编辑原生角色（`native-roles.json`）时，可按角色独立开启护栏：
- **可写路径**：按工作区相对路径填写，每行一项，`*` 不跨目录（例如编剧锁定 `projects/*/narration-draft.md`，审稿人锁定 `projects/*/reviews/*.notes.md`）。
- **只读命令**：按 argv 参数逐项校验；命令拼接、重定向、解释器、越界路径、`..`、符号链接和硬链接均被拒绝。
- **联网搜索、子代理与只读 MCP**：独立开关；MCP 优先填写精确的 `server:tool`（`server:*` 会覆盖该服务其他可授权工具），原生列表不会自动安装或启动未配置的服务。

保存后新建或重开会话生效。未知工具、工作区冲突的 `.agents` 钩子配置、无效授权与钩子异常均按 fail-closed 拒绝。普通 Antigravity 和 Claude Code 会话不添加任何包装器。升级 CLI 后可按[验收记录](docs/acceptance.md)重新做隔离验证。

### 申请、审批和吊销

六种引擎都可以担任负责人或成员。角色的基础权限随配置保存，临时授权严格绑定到工作区、负责人、成员和任务。以下代码块须单独放在相应角色最终回复的末尾，成员每次可申请 1 至 3 项：

```robots-capability-request
{"capability":"write_paths","scope":["projects/demo/notes.md"],"duration":"once","reason":"记录编导委托核实的原文页码"}
```

主负责人核对申请编号和理由后，可原样批准、缩小 `scope`、缩短 `duration` 或改为 `deny` 并附说明（实际使用时替换为通知中的 `requestId`）：

```robots-capability-decision
{"requestId":"REQUEST_ID","decision":"approve","duration":"once","note":"仅记录页码"}
```

已知需要的临时权限也可以直接写进 `robots-task` 的 `grants` 数组（最多 3 项，`profile` 替换为实际成员 ID）：

```robots-task
{"profile":"MEMBER_ID","key":"verify-paper","task":"核对原文第二页并回报","grants":[{"capability":"mcp_tools","scope":["library:read_page"],"duration":"task"}]}
```

- **生命周期**：`once` 在放行一次时原子扣减（即使后续操作失败也不返还）；`task` 在该任务工作及待处理审批回合结束后自动回收；`session` 在关闭或归档会话时回收；看板中的「立即吊销」立即阻止后续使用。
- **Codex 动态授权**：只接受本机已登记或已发现可信来源中的 `skills` 与精确 `mcp_tools`（`来源ID:工具名` 或 `服务名:工具名`），申请、审批与调用全程核验 SHA-256。技能目录在下次查询或回合前通过 `skills/extraRoots/set` 刷新；临时 MCP 工具由成员通过 `robots_use_grant` 在单项隔离 app-server 中按次加载（新接入的服务同样生效）。旧线程缺少该入口时，用新任务 key 重新派工。
- **原生角色动态授权**：支持 `write_paths`、`shell_commands`、`web_search`、`subagents`、`mcp_tools`。优先填写最小明确范围。禁止通过审批修改主机配置、策略、护栏、授权目录和插件程序。能力许可与用户对作品或业务操作的批准互相独立。
- **存储与审计**：本机 `role-allowlist/runtime-grants/<agentId>.json`（`0700`/`0600`）是授权权威文件；工作区元数据的 `robots.capreq.*`、`robots.capgrant.*` 供看板展示，已失效记录可保留审计。请勿手动编辑或跨机移植运行时授权。

### 权限和数据边界

- Robots 在主机保存角色配置、来源路径和摘要；工作区元数据记录派发状态、回执和待送达回报。提示词、申请理由与工具结果会经过配置的模型服务。
- 白名单限制受管 Codex 会话中的原生 Skill 和 MCP 发现与调用；文件读写仍受原有沙箱控制。若 shell 本来就能读某个 `SKILL.md`，取消该 Skill 授权不会阻止直接读取文件。
- Claude Code、GitHub Copilot、OpenCode、Pi 和 Antigravity 角色只保存在 Robots 中。删除角色不会卸载提供方、清除其配置或删除历史会话。
- 新建 Codex 角色默认使用 **Auto-review**。插件启用后，普通 Codex 和继承 Codex 的 provider 创建会话时若未指定审批模式，也会使用 Auto-review；显式选择的模式会保留。
- 插件以主机账号权限运行，启动所选 CLI 和获准的服务。同一系统账号下的其他进程仍可访问该账号的文件。请妥善保管配置、授权和备份，只连接可信的 MCP 服务。

## 用一段提示词安装

将项目检出或解压到要长期保留的目录，在此目录打开可使用终端的本地编码助手，复制下面整段。Paseo 的插件信任弹窗由使用者确认。

```text
请从当前目录为我安装 Robots for Paseo，包括适用于此构建的模型菜单补丁。先阅读 README.zh-CN.md，核对 paseo-plugin.json 的 id 和本机 Paseo、所选提供方 CLI、Python 和 Node 版本。识别正在使用的主机，备份该主机配置及已有 Robots 策略到仅自己可读的目录，只报告备份路径。保留原 Profile/provider ID、会话、登录和授权。用官方 paseo plugin install 从当前目录安装，核对运行状态。如果客户端已提供 addModelPickerFilter，就使用原生接口。否则按 README 的命令为精确匹配的 macOS 0.20.3 构建准备、安装并验证项目内的补丁；已有备份先检查 status，遇到不匹配就保留可用的插件并报告原因。不要覆盖未知文件、关闭系统安全检查、打印密钥或中断运行中的会话。最后列出插件状态、补丁状态、备份位置、撤销命令和需我完成的信任或重新打开客户端步骤。
```

## 手动安装与验证

请使用支持私有文件权限和文件锁的 POSIX 主机。主机需要 Paseo 0.18.2 及以上版本、Python 3.11 及以上版本。请让 daemon 能运行 `python3`、`paseo` 和所选提供方的 CLI。先启用提供方并登录，再选择模型。仅使用其他提供方时，无需安装 Codex。可选 macOS 补丁另需 Node.js。自定义 `PASEO_HOME` 时，CLI 需用对应的 `--home` 或 `--host`。

从 [v1.11.0 发布页](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.0) 下载安装包，对照 `SHA256SUMS` 中压缩包对应行的 SHA-256 核对后解压到长期保留的目录，在该目录执行以下命令：

```sh
paseo plugin install "$PWD"
paseo plugin ls codex-role-allowlist --json
```

在已连接的客户端信任 Robots，从侧栏打开它以初始化主机运行目录。首次安装没有预置角色。新建 Codex 角色从空授权开始，编辑器会更新主机的 Profile 和提供方绑定。其他角色保存到 daemon 目录的 `role-allowlist/native-roles.json`。升级前备份主机配置和 `role-allowlist/`，保留安装目录和会话存储。原目录更新后运行 `paseo plugin reload codex-role-allowlist`。可选管理技能见 [robots-manager](skills/robots-manager/SKILL.md)。

## 升级与归档

升级前请另行备份当前源码、主机配置、`role-allowlist/` 和默认团队设置。安装器在替换文件前检查原运行时的摘要，识别到兼容升级后自动创建 `backup-robots-*` 目录。若检测到未知修改，请先核对差异。修改基础权限后需要新建或重开受影响的会话。旧会话缺少临时工具时，使用新任务 key 重新派工。

将岗位迁移到其他提供方时，请另建角色。受管 Codex 角色的策略条目标记为 `"archived": true` 后会从新团队的可选名单移除，原有会话仍使用原启动器校验。保留旧的角色 ID、提供方绑定和可信来源。降级前先结束受影响的工作并吊销临时授权，再恢复匹配的旧版源码和配置。请保留备份后新增的用户改动。旧版可能无法读取 Antigravity 角色和归档标记。

### Codex 升级兼容

从 1.9.1 开始，启动器接受标准 Codex 版本字符串，随后校验原生协议、配置来源、发现开关和实际 Skills/MCP 目录。通过这些检查的 Codex 升级可自动使用。遇到未知配置层、缺失的发现信息或意外能力时，会返回可定位的诊断并阻止该受管操作。

新建和恢复线程、模型回合前都会再次校验。协议发生实质变化时仍可能需要更新 Robots。升级时保留主机配置和 Codex 会话目录。若必要检查失败，可使用已经验证的 Codex 版本或安装适配后的 Robots，再在 Paseo 中刷新 provider。已有聊天继续使用保存的原生线程 ID。

### 手动应用模型菜单补丁

侧栏、团队和工具隔离可直接使用。**若要在原版 Paseo 0.20.3 的对话模型菜单中隐藏受管角色，需要由使用者自行应用项目内的补丁。** 安装插件不会修改 Paseo.app。补丁只管模型菜单的显示。提供 `addModelPickerFilter` 的客户端会自动使用插件接口。相关上游提案见 [Paseo PR #12710](https://github.com/getpaseo/paseo/pull/12710)。

先确保可以重新安装同版本官方应用。修改应用资源会影响 macOS 对原始签名的校验。若系统拒绝运行，请恢复原资源或重装官方应用。先结束需要保留的交互，再重新打开客户端以载入资源。

```sh
app="/Applications/Paseo.app"
backup="$HOME/Library/Application Support/Robots/patch-backups/picker-0.20.3"
python3 tools/patch_composer_picker.py prepare --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py install --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py status  --app "$app" --output "$backup"
```

首次运行 `prepare` 会校验版本、原始 JS 摘要及两种压缩资源，并备份到新目录。已有备份时从 `status` 开始。安装后 `.js`、`.js.gz`、`.js.br` 应均为 `patched`。撤销后应均为 `original`：

```sh
python3 tools/patch_composer_picker.py restore --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py status  --app "$app" --output "$backup"
```

Paseo 升级可能替换资源。新版本优先使用原生接口。脚本遇到未知构建会拒绝应用。请勿把旧备份还原到新应用上。插件和角色授权可独立于这项显示补丁使用。

## 开发与验收

```sh
npm ci --ignore-scripts
npm run typecheck
npm test
python3 tools/package_robots.py
```

发布包生成在 `dist/`，含插件、启动器、双语文档及可选补丁。实测环境、步骤与结果见[验收记录](docs/acceptance.md)。
