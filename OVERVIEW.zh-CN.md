# Robots

从 Paseo 左侧栏打开 Robots，按分类管理 Codex 角色，为每个角色配置职责、模型、思考强度、Skills 和 MCP。新建工作区时可以指定负责人，由它挑选同分类的成员处理任务。

角色沿用主机上的 Codex CLI、app-server 和登录。新角色从空白名单开始，新建和恢复受管会话时都会校验角色绑定及授权来源。角色编辑、授权、团队选择及配置诊断均跟随 Paseo 的英文或简体中文设置。原版 0.20.3 的模型菜单可由用户按 README 自行应用可选补丁。

已验证 macOS、Paseo Desktop 0.19.1 与 0.20.3、Codex CLI 0.173.0 和 Python 3.11 以上版本。请让 daemon 能够执行 python3、codex 和 paseo。自定义主机目录时需在 daemon 进程设置 PASEO_HOME。

插件在主机上读取技能和 MCP 定义，将角色、授权和启动器保存到 daemon 目录。提示词和工具结果会通过所配置的模型提供方发送。白名单控制原生技能和工具调用，shell 能读取的文件由现有沙箱决定。
