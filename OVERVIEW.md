# Robots

Build a team in Paseo with Codex, Antigravity, Claude Code, GitHub Copilot, OpenCode and Pi. Choose a lead and assign each role a model, responsibilities and instructions. The lead can dispatch up to four independent tasks at a time. Each member has its own conversation. The team board links assignments, reports and permission requests to those conversations.

The interface, team prompts and approval messages support English and Simplified Chinese. The optional desktop model picker patch is separate from the plugin.

## How teams work

Choose a lead when creating a workspace. Robots preselects all available roles in the lead’s category across providers. Open Edit roster to choose individual members or apply a saved roster. On narrow layouts, Edit team opens the lead and roster in one scrollable dialog. Members share a working directory, so schedule overlapping edits in sequence. A guarded member can ask for additional access. The lead may approve a smaller scope or shorter duration, deny the request, or attach temporary grants to an assignment. The board shows pending requests and decisions and lets you revoke active grants.

## Host requirements

The daemon needs Paseo 0.18.2 or later, Python 3.11 or later, and the installed, signed-in CLIs for the providers you choose. Make the executables available to the daemon. Use a POSIX host with private file permissions and file locking. Testing used macOS, Paseo 0.22.4 and Codex CLI 0.180.0. Hard hooks require launch wrapping and the verified CLI versions, agy 1.6.4 or Claude Code 2.1.197. Unsupported hard-hook versions block startup. Open or reopen roles after changing their base permissions.

## Where permissions apply

| Engine | Enforcement |
| --- | --- |
| Codex | The launcher verifies local Skill and MCP sources with SHA-256. It refreshes Skill roots and runs temporary MCP calls in a separate one-tool app-server. Existing shell and file access follow the Codex sandbox. |
| Antigravity and Claude Code | Enabling the guardrail adds a per-agent launchWrap and an isolated PreToolUse hook to Robots sessions. The hook checks writes, commands, web search, subagents and MCP tools before execution. It denies unknown actions or unusable grant state. Ordinary sessions receive no wrapper. |
| GitHub Copilot, OpenCode and Pi | The optional permission gate checks requests the provider submits to Paseo. Actions the provider runs without asking are outside this gate. |

A one-use grant expires at admission. Task grants expire when the associated work finishes and session grants when the agent closes or is archived. Revocation affects future checks. It cannot recall a call already admitted or erase content already returned. A lead cannot grant changes to the plugin, its policies or host configuration through this protocol.

## Data and trust

The backend runs with the daemon account's privileges. It reads local Skill and MCP definitions, launches processes, and writes role profiles and provider bindings. It stores policies, private hook settings, backups and per-agent records under the daemon home's role-allowlist directory. The runtime-grants directory holds requests, decisions, active grants and usage history. Workspace metadata includes task receipts, reports and a view of approvals. Treat these files and backups as private.

Prompts, assignment text, requests, reports and tool results may pass between the selected providers and their model services. Approved MCP servers run under their own configuration. Only register servers you trust. Robots does not provide operating-system isolation from other programs running as the same user.
