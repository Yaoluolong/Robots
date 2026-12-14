# Robots for Paseo

![Robots for Paseo 封面](assets/robots-cover.png)

[English](README.md) · 简体中文

Robots 把一个 Paseo Agent Profile 变成一个有明确职责和权限的 Codex 角色。例如，“玩法程序”可以使用开发技能和调试 MCP，“模块单元测试”只获得测试技能，MCP 留空。两个角色可以在同一仓库工作，拥有不同的原生工具目录。

**Robots 仅支持 Codex 角色。** 角色编辑、按角色隔离 Skills 和 MCP，以及工作区组队，都依赖 Codex CLI 和 app-server。受管角色可以使用继承自 `codex` 的自定义 Paseo provider。

## 插件特色

- **按角色隔离 Skills 和 MCP。** 每个受管角色使用独立白名单。空名单为零授权。启动器根据启动方传入的一对一 Profile / provider 绑定识别角色。受信来源按路径及摘要校验，同名条目不能替代获准来源。MCP 可授权整个服务器，来源支持工具限制时还可缩小到指定工具。
- **保留真实 Codex 会话。** 新建和恢复受管会话时，启动器在模型调用前校验原生目录，绑定或来源异常会阻止启动。继续使用主机 Codex CLI、app-server 和已有的 ChatGPT 登录。角色在原生会话中只看得到、也只能调用自己的授权项。撤销授权后，重开会话会重新校验。直接用 shell 读取 SKILL.md 的能力取决于文件权限和原有沙箱。
- **在一个界面管理角色。** 从左侧栏打开 Robots，按分类查看角色和使用中的会话。新建或编辑时可以设置名字、分类、系统提示词、模型、该模型支持的思考强度，以及技能和 MCP。搜索候选来源、展开列表、核对路径与摘要后保存。
- **按工作区组队。** 新建工作区时选择负责人，在第一条消息写下目标。负责人与用户对齐需求，从同分类中派遣成员并接收任务回报。同一任务可续派和合并回报。
- **跟随 Paseo 语言。** 在「设置 → 通用 → 语言」切换 English 或简体中文。界面标签、授权说明、插件生成的配置诊断会跟随切换。已保存的角色名、分类、系统提示词及 Skill/MCP 标识保留原文；新团队的负责人指令与任务回报使用创建工作区时的语言。未记录语言的旧团队延续中文回报，历史消息保留原文。上游工具返回的原始诊断可能使用它自己的语言。

## 用一段提示词安装

将项目检出或解压到要长期保留的目录，在此目录打开可使用终端的本地编码助手，复制下面整段。Paseo 的插件信任弹窗由使用者确认。

```text
请从当前目录为我安装 Robots for Paseo，包括适用于此构建的模型菜单补丁。先阅读 README.zh-CN.md，核对 paseo-plugin.json 的 id 和本机 Paseo、Codex、Python、Node 版本。识别正在使用的主机，备份该主机配置及已有 Robots 策略到仅自己可读的目录，只报告备份路径。保留原 Profile/provider ID、会话、登录和授权。用官方 paseo plugin install 从当前目录安装，核对运行状态。如果客户端已提供 addModelPickerFilter，就使用原生接口。否则按 README 的命令为精确匹配的 macOS 0.20.3 构建准备、安装并验证项目内的补丁；已有备份先检查 status，遇到不匹配就保留可用的插件并报告原因。不要覆盖未知文件、关闭系统安全检查、打印密钥或中断运行中的会话。最后列出插件状态、补丁状态、备份位置、撤销命令和需我完成的信任或重新打开客户端步骤。
```

## 手动安装与验证

在运行 Paseo daemon 的 macOS 主机上操作。当前组合经 Paseo Desktop 0.21.3 与 Codex 0.177.4 验证，早期验收使用 Codex 0.173.0。需要 Python 3.11 或以上；补丁另需 Node.js。确认 daemon 的 PATH 可找到 python3、codex 和 paseo，并使用已登录的 Codex。若 daemon 使用自定义 PASEO_HOME，CLI 需用对应的 --home 或 --host。

```sh
paseo plugin install "$PWD"
paseo plugin ls codex-role-allowlist --json
```

在已连接的 Paseo 客户端信任 Robots，从侧栏打开它以初始化主机运行目录。首次安装没有预置角色。创建角色后先保存空名单，再按职责授予需要的来源。插件读取本机候选来源，将策略和受管启动器写入 daemon 目录下的 role-allowlist，将角色与 provider 配置写入该主机的 config.json。请保留安装目录、daemon 目录及 Codex 会话存储。升级现有安装前备份这些配置，沿用原主机及绑定。可选的 Codex 管理技能位于 [robots-manager](skills/robots-manager/SKILL.md)。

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

Paseo 升级可能替换资源。新版本优先使用原生接口；脚本遇到未知构建会拒绝应用。请勿把旧备份还原到新应用上。插件和角色授权可独立于这项显示补丁使用。

## 开发与验收

```sh
npm ci --ignore-scripts
npm run typecheck
npm test
python3 tools/package_robots.py
```

发布包生成在 dist/，含插件、启动器、双语文档及可选补丁。实测环境、步骤与结果见[验收记录](docs/acceptance.md)。
