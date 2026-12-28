# Robots for Paseo

![Robots for Paseo 封面](assets/robots-cover.png)

[English](README.md) · 简体中文

在 [Paseo](https://paseo.sh/) 里用 **Codex、Antigravity、Claude Code、GitHub Copilot、OpenCode 和 Pi** 组建团队。把目标交给负责人，成员在各自的会话中执行任务。你可以从「Robots 团队」看板查看进度、打开会话并核对交付物。

[组建团队](#组建团队) · [手动安装](#手动安装与验证) · [下载安装包](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.0) · [验收记录](docs/acceptance.md)

## 组建团队

1. 打开 **Robots → 新建角色**，选择提供方、模型和思考强度，填写职责。已有角色的提供方固定，更换时请新建角色。
2. 将角色放到同一分类。比如让 Claude Code 担任游戏制作人、Codex 编写关卡规则、OpenCode 编写测试用例。新建工作区时选制作人为负责人，开启 **指定成员**，手动勾选另外两人。自动选人只限同分类、同提供方。也可以在负责人设置中保存默认跨提供方成员，新建工作区时按需取消。清空勾选后仅负责人工作。
3. 在首条消息写明目标和验收条件。负责人每批最多派发 4 个独立任务。成员共享工作目录，修改同一文件的任务建议依次安排。
4. 打开 **Robots 团队** 面板，或在命令中心搜索 **Robots · 团队任务**。按待处理、待回报和已回报筛选，点击卡片查看会话。会话空闲不能证明已收到回报。

请在派工前核对[各引擎的权限边界](#管理角色与权限)。角色职责、任务、申请理由、审批结果、回报及工具输出可能发送给所选服务。

## 界面截图

[![新建角色时选择 Claude Code](assets/robots.zh-CN.png)](assets/robots.zh-CN.png)

上图为 v1.10.0 的角色创建示例。v1.11.0 新增原生角色护栏和团队看板的临时授权记录。下方的[角色列表](assets/role-management.zh-CN.png)、团队组建和任务看板截图来自 1.8.0 的接星星游戏示例。任务回复由本地模拟生成。点击图片查看原图。

| 团队组建 | 任务看板 |
| --- | --- |
| [![选定制作人、关卡策划和测试工程师](assets/team-setup.zh-CN.png)](assets/team-setup.zh-CN.png) | [![一项待回报，一项已回报](assets/task-board.zh-CN.png)](assets/task-board.zh-CN.png) |

## 插件特色

- **按 Codex 角色隔离 Skills 和 MCP。** 每个受管角色使用独立白名单。基础名单为空时，默认不授予技能和 MCP 工具。启动器根据启动方传入的一对一 Profile / provider 绑定识别角色。受信来源按路径及摘要校验，同名条目不能替代获准来源。MCP 可授权整个服务器，来源支持工具限制时还可缩小到指定工具。
- **保留真实 Codex 会话。** 新建和恢复受管会话时，启动器在模型调用前校验原生目录，绑定或来源异常会阻止启动。继续使用主机 Codex CLI、app-server 和已有的 ChatGPT 登录。角色在原生会话中只看得到、也只能调用自己的授权项。撤销授权后，重开会话会重新校验。直接用 shell 读取 SKILL.md 的能力取决于文件权限和原有沙箱。
- **在一个界面管理角色。** 从左侧栏打开 Robots，按分类查看角色和使用中的会话。按名字、分类、模型、提供方、Skill 或 MCP 搜索角色，配置提示词、模型和思考强度。搜索候选来源、展开列表、核对路径与摘要后保存。
- **按工作区组队。** 新建工作区时选择负责人，在第一条消息写下目标。负责人与用户对齐需求，从同分类中派遣成员并接收任务回报。同一任务可续派和合并回报。
- **跟随 Paseo 语言。** 在「设置 → 通用 → 语言」切换 English 或简体中文。界面标签、授权说明、插件生成的配置诊断会跟随切换。已保存的角色名、分类、系统提示词及 Skill/MCP 标识保留原文。新团队的负责人指令、任务回报和审批通知使用创建工作区时的语言。未记录语言的旧团队延续中文回报，历史消息保留原文。上游工具返回的原始诊断可能使用它自己的语言。

## 管理角色与权限

| 提供方 | 执行范围 |
| --- | --- |
| Codex | `codex-launcher` 校验 `policy.json` 中的角色绑定、技能和 MCP 来源。 |
| Antigravity、Claude Code | `hard-hook` 在受管会话执行工具前检查，要求提供方支持启动包装。已验证 agy 1.6.4、Claude Code 2.1.197。未验证的 CLI 版本会阻止已开启硬护栏的会话启动。 |
| GitHub Copilot、OpenCode、Pi | `permission-gate` 只检查提供方提交给 Paseo 的权限请求。 |

### 启用原生护栏

编辑原生角色时，在护栏设置中开启检查。可写路径按工作区填写，每行一项，`*` 不跨目录。例如编剧只写 `projects/*/narration-draft.md`，审稿人只写 `projects/*/reviews/*.notes.md`。只读命令按参数逐项检查。命令拼接、重定向、解释器、越界路径和符号链接都会被拒绝。联网搜索和子代理单独开关。只为可信、已接入的只读 MCP 工具填写 `server:tool`。`server:*` 会同时覆盖该服务其他可授权工具，优先填具体名称。

保存后新建或重开会话。Antigravity 与 Claude Code 在带 Robots 身份标记且已开启护栏的会话加载 `launchWrap` 和独立 `PreToolUse` 钩子。前者使用独立 `--gemini-dir`，后者使用独立 `--settings`。未知工具、配置冲突、无效授权和钩子处理异常默认拒绝。普通 Antigravity 和 Claude Code 会话不添加启动包装器。Copilot、OpenCode、Pi 只检查 `agent.permission.before` 收到的事件，提供方直接执行的操作不在覆盖范围内。

### 申请、审批和吊销

六种引擎都可以担任负责人或成员。角色的基础权限随配置保存，临时授权绑定到工作区、负责人、成员和任务。以下代码块须单独放在相应角色最终回复的末尾。成员每次可申请 1 至 3 项。例中编剧申请一次写入指定资料说明的权限。

```robots-capability-request
{"capability":"write_paths","scope":["projects/demo/notes.md"],"duration":"once","reason":"记录编导委托核实的原文页码"}
```

负责人核对请求中的申请编号和理由，可原样批准、缩小范围、缩短期限或拒绝。实际使用时换成通知中的 `requestId`。拒绝时将 `decision` 改为 `deny`，并在 `note` 中说明替代方案。

```robots-capability-decision
{"requestId":"REQUEST_ID","decision":"approve","duration":"once","note":"仅记录页码"}
```

已知需要的权限也可以直接写进 `robots-task` 的 `grants` 数组，最多三项。`profile` 必须换成实际成员 ID。

```robots-task
{"profile":"MEMBER_ID","key":"verify-paper","task":"核对原文第二页并回报","grants":[{"capability":"mcp_tools","scope":["library:read_page"],"duration":"task"}]}
```

- `once` 在放行一次时扣减，后续执行失败也不会返还。`task` 在同一任务的工作及待处理审批回合结束后回收。`session` 在关闭或归档会话时回收。看板中的「立即吊销」阻止后续使用，已经放行的调用可能继续执行。
- Codex 的 `codex-launcher` 只允许 `skills` 与精确的 `mcp_tools`。技能使用可信来源 ID 或唯一名称，MCP 使用 `来源ID:工具名` 或 `服务名:工具名`。申请、审批、调用均核验 SHA-256，不能提交任意路径。技能目录在下次查询或回合前通过 `skills/extraRoots/set` 刷新。成员可用 `robots_use_grant` 调用批准项，传入 `capability`、`target` 和 MCP 的 `arguments`。无论原服务是否已启动，临时工具都在单项隔离 app-server 中按次加载。旧线程没有该入口时，用新任务 key 重新派工。
- 原生护栏可申请 `write_paths`、`shell_commands`、`web_search`、`subagents`、`mcp_tools`。联网和子代理范围为空时表示可授权的全部范围，推荐填写具体搜索词或工具名。禁止通过审批修改主机配置、策略、护栏、授权目录和插件程序。能力许可与用户对作品或业务操作的批准互相独立。
- 本机 `role-allowlist/runtime-grants/<agentId>.json` 是授权依据，文件只允许主机账号读取和写入。工作区元数据的 `robots.capreq.*`、`robots.capgrant.*` 供看板展示。已失效授权可保留审计记录。请勿手动编辑或移植运行时授权。

### 权限和数据边界

- Robots 在主机保存角色配置、来源路径和摘要。工作区元数据记录派发状态、回执和待送达的回报内容。提示词和工具结果会经过配置的模型服务。
- 白名单限制受管 Codex 会话中的原生 Skill 和 MCP 发现与调用。文件读写仍受原有沙箱控制。若 shell 本来就能读某个 `SKILL.md`，取消该 Skill 授权不会阻止直接读取文件。
- Claude Code、GitHub Copilot、OpenCode、Pi 和 Antigravity 角色只保存在 Robots 中。删除角色不会卸载提供方、清除其配置或删除历史会话。
- 新建 Codex 角色默认使用 **Auto-review**。插件启用后，普通 Codex 和继承 Codex 的 provider 创建会话时若未指定审批模式，也会使用 Auto-review。显式选择的模式会保留。
- 插件以主机账号权限运行，启动所选 CLI 和获准的服务。同一系统账号下的其他进程仍可访问该账号的文件。请妥善保管配置、授权和备份，只连接可信的 MCP 服务。

## 用一段提示词安装

将项目检出或解压到要长期保留的目录，在此目录打开可使用终端的本地编码助手，复制下面整段。Paseo 的插件信任弹窗由使用者确认。

```text
请从当前目录为我安装 Robots for Paseo，包括适用于此构建的模型菜单补丁。先阅读 README.zh-CN.md，核对 paseo-plugin.json 的 id 和本机 Paseo、所选提供方 CLI、Python 和 Node 版本。识别正在使用的主机，备份该主机配置及已有 Robots 策略到仅自己可读的目录，只报告备份路径。保留原 Profile/provider ID、会话、登录和授权。用官方 paseo plugin install 从当前目录安装，核对运行状态。如果客户端已提供 addModelPickerFilter，就使用原生接口。否则按 README 的命令为精确匹配的 macOS 0.20.3 构建准备、安装并验证项目内的补丁；已有备份先检查 status，遇到不匹配就保留可用的插件并报告原因。不要覆盖未知文件、关闭系统安全检查、打印密钥或中断运行中的会话。最后列出插件状态、补丁状态、备份位置、撤销命令和需我完成的信任或重新打开客户端步骤。
```

## 手动安装与验证

请使用支持私有文件权限和文件锁的 POSIX 主机。主机需要 Paseo 0.18.2 及以上版本、Python 3.11 及以上版本。请让 daemon 能运行 `python3`、`paseo` 和所选提供方的 CLI。先启用提供方并登录，再选择模型。仅使用其他提供方时，无需安装 Codex。可选 macOS 补丁另需 Node.js。自定义 PASEO_HOME 时，CLI 需用对应的 `--home` 或 `--host`。

从 [v1.11.0 发布页](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.0) 下载安装包，对照 SHA256SUMS 中压缩包对应行的 SHA-256 核对后解压到长期保留的目录，在该目录执行以下命令。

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

侧栏、团队和工具隔离可直接使用。**若要在原版 Paseo 0.20.3 的对话模型菜单中隐藏受管角色，需要由使用者自行应用项目内的补丁。** 安装插件不会修改 Paseo.app。补丁只管模型菜单的显示。提供 addModelPickerFilter 的客户端会自动使用插件接口。相关上游提案见 [Paseo PR #12710](https://github.com/getpaseo/paseo/pull/12710)。

先确保可以重新安装同版本官方应用。修改应用资源会影响 macOS 对原始签名的校验。若系统拒绝运行，请恢复原资源或重装官方应用。先结束需要保留的交互，再重新打开客户端以载入资源。

```sh
app="/Applications/Paseo.app"
backup="$HOME/Library/Application Support/Robots/patch-backups/picker-0.20.3"
python3 tools/patch_composer_picker.py prepare --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py install --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py status  --app "$app" --output "$backup"
```

首次运行 prepare 会校验版本、原始 JS 摘要及两种压缩资源，并备份到新目录。已有备份时从 status 开始。安装后 .js、.js.gz、.js.br 应均为 patched。撤销后应均为 original。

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

发布包生成在 dist/，含插件、启动器、双语文档及可选补丁。实测环境、步骤与结果见[验收记录](docs/acceptance.md)。
