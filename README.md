# Robots for Paseo

![Robots for Paseo](assets/robots-cover.png)

English · [简体中文](README.zh-CN.md)

**Build a truly project-isolated AI agent team in [Paseo](https://paseo.sh/).**

Most multi-agent setups throw every global Skill, MCP server, and shell/write permission into one shared pool—so a writer can overwrite project specs, a reviewer can search the web out of scope, or a game project inherits unrelated SaaS or finance tools.

**Robots** isolates teams by **project workspace, role category, and per-role least-privilege boundaries** across **Codex, Antigravity, Claude Code, GitHub Copilot, OpenCode, and Pi**. Each role gets only the Skills, MCP tools, paths, and commands its job requires—and when a task legitimately exceeds those boundaries, the member requests temporary access from the workspace lead instead of running with permanent blanket permissions.

[Why Project Isolation](#why-project-isolated-agent-teams) · [Walkthrough](#build-a-team) · [Permissions](#permissions) · [Temporary Access](#temporary-access) · [Install](#manual-installation) · [Release archive](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.2) · [Verification](docs/acceptance.md)

## Why project-isolated agent teams?

Robots enforces isolation across four concrete layers rather than relying on system prompts alone:

| Isolation layer | What stays isolated | How Robots enforces it |
| --- | --- | --- |
| **1. Project & workspace scope** | Each project runs its own team category, lead, fixed roster, task receipts, reports, and approvals—without leaking into other workspaces or ordinary sessions. | Workspace metadata (`robots.team`, `robots.leaderAgent`, `robots.task.*`, `robots.report.*`) binds every dispatch, report, and grant to `(workspaceId, leadId, memberId, roleId, taskKey)`. Ordinary sessions receive no wrapper or override. |
| **2. Per-role capability allowlists** | A role only sees and calls what its job needs—no ambient global MCPs, stray Skills, or unapproved write paths. | **Codex**: dedicated launcher + `policy.json` (empty by default, SHA-256 pinned Skills & MCP tool subsets). **Antigravity & Claude Code**: per-agent `launchWrap` + isolated `PreToolUse` hook checking paths, commands, web search, subagents, and read-only MCP tools. **Copilot / OpenCode / Pi**: `permission-gate` on `agent.permission.before`. |
| **3. Lead-approved temporary escalation** | Isolation without deadlocks: guarded members cannot self-escalate, but can request scoped temporary capabilities when blocked. | Unified protocol across all six engines (`robots-capability-request` → `robots-capability-decision` / `robots-task.grants`) persisted per agent in daemon-private `runtime-grants/<agentId>.json` (`0700`/`0600`). Supports scope narrowing, `once` / `task` / `session` auto-expiry, and one-click revocation. |
| **4. Immutable system boundaries** | Even a workspace lead cannot weaken host or plugin security. | Path canonicalization rejects `..`, symlinks, hardlinks, and reserved/config directories; commands are parsed by argv tokens (no chaining, redirection, or arbitrary interpreters); host config, role policies, hook files, runtime grants, and plugin code are permanently non-delegable. |

```mermaid
flowchart LR
  User["Project Goal (Workspace A)"] --> Lead["Workspace Lead (e.g. Codex)"]
  Lead -->|"robots-task (+ optional grants)"| M1["Codex Role (codex-launcher: SHA-256 Skills & MCP)"]
  Lead -->|"robots-task"| M2["Antigravity / Claude Role (hard-hook: PreToolUse)"]
  Lead -->|"robots-task"| M3["Copilot / OpenCode / Pi Role (permission-gate)"]
  M2 -.->|"Blocked -> robots-capability-request"| Lead
  Lead -.->|"Approve / Narrow / Deny -> runtime-grants"| M2
  M1 --> Board["Workspace Team Board (Receipts, Reports & Revoke)"]
  M2 --> Board
  M3 --> Board
```

### Example: multiple isolated project teams on one host

On a single Paseo host, you can maintain completely separate categories without cross-project tool contamination:

- **Video Production team**: A Codex director (planning & review MCP tools) + Antigravity Gemini writer (hard-hook restricted to `projects/*/narration-draft.md`, no web search) + Antigravity Gemini independent reviewer (hard-hook restricted to `projects/*/reviews/*.notes.md`, separate session) + Codex visual, audio, music, and research specialists with distinct Skill/MCP allowlists.
- **Game Dev or SaaS team**: Separate categories with their own build, QA, and browser MCP allowlists—none of which ever appear inside the Video Production roles' catalogs.

## Build a team

1. Open **Robots → New Robot**. Choose a provider, select a model and reasoning effort, assign a **category** (your project team boundary), and configure its allowlist or guardrail. To switch an existing role to another provider, create a new role.
2. Put collaborating roles in the same category. When you select a lead, Robots preselects every available member in that category across providers. Open **Edit roster** to review and adjust the list. On narrow layouts, **Edit team** opens one scrollable dialog for the lead and roster. Clear every selection for a solo lead. To reuse saved cross-provider members from the lead’s settings, choose **Apply saved roster**. Turning off **Select members** switches to automatic delegation within the lead’s category and provider.
3. Give the lead a goal and acceptance criteria in the first message. The lead can dispatch up to **four independent tasks** in a single batch. Assign overlapping file edits in sequence because members share the workspace directory.
4. Open **Robots team** or search for **Robots · Team tasks** in the Command Center. Filter tasks by attention, waiting, or reported; inspect pending capability requests and active grants; revoke temporary access in one click; and jump straight into any member conversation. An idle session alone does not confirm a report.

[![Robots role management in Paseo](assets/robots.png)](assets/robots.png)

The screenshot shows the v1.10.0 role editor with sample data. In v1.11.0, choose a native role to configure guardrails, or open the team board to review capability requests, decisions, and active grants. Check each [provider’s enforcement limits](#permissions) before assigning sensitive work.

## Key capabilities

- **Project-scoped teams and fixed rosters.** Bind a lead and roster per workspace. Apply a saved roster from the lead’s settings when you need to reuse it.
- **Least-privilege Codex isolation without losing native sessions.** Every managed Codex role starts with empty grants, pins trusted Skill and MCP sources by real path and SHA-256 digest, and validates native catalogs on every new and resumed session—while keeping your host Codex CLI, app-server, and existing login.
- **Hard PreToolUse guardrails for Antigravity and Claude Code.** Guarded Robots sessions run behind per-agent `launchWrap` with isolated config (`--gemini-dir` for `agy`, `--settings` + `--strict-mcp-config` for `claude`), failing closed on unknown tools, missing grant state, or hook errors—while leaving ordinary sessions completely untouched.
- **Cross-engine temporary capability escalation.** Guarded members on all six engines can request temporary access beyond their base boundary; the workspace lead approves, narrows, denies, or pre-grants per task, with automatic expiry and instant revocation.
- **Durable parallel dispatch and merged reports.** Up to 4 parallel tasks per lead reply, receipt-backed retries and deduplicated/merged reports that survive plugin reloads, plus a bilingual English / Simplified Chinese UI that follows Paseo’s language setting.

## Permissions

| Provider | Enforcement mode | What Robots checks |
| --- | --- | --- |
| **Codex** | `codex-launcher` | Role-bound Skills and MCP servers/tool subsets in `policy.json` (SHA-256 pinned). New roles start with empty grants. |
| **Antigravity, Claude Code** | `hard-hook` | Every tool invocation in guarded Robots sessions via per-agent `launchWrap` + isolated `PreToolUse` hook (`agy --gemini-dir` or `claude --settings`). |
| **GitHub Copilot, OpenCode, Pi** | `permission-gate` | Checks `agent.permission.before` requests submitted to Paseo. Actions the provider runs without requesting Paseo approval are outside this gate. |

For **Codex**, review the source path and digest before granting a Skill or MCP tool in the editor. Prefer a tool subset; a server-level grant can expose every tool the server enables. Use the local [Robots manager](skills/robots-manager/SKILL.md) to inspect the catalog or run `python3 skills/robots-manager/scripts/robots.py list`.

For **native roles** (`native-roles.json`), enable guardrails individually per role. Configure workspace-relative write globs, read-only commands, web search, subagent switches, and trusted read-only MCP tools (`server:tool`). For example, a writer can be locked to `projects/*/narration-draft.md` and a reviewer to `projects/*/reviews/*.notes.md`. Each wildcard stays within one path segment; commands are validated by argv tokens (chaining, redirection, arbitrary interpreters, `..`, symlinks, hardlinks, and unrecognized tools are refused). The native list does not install or start absent MCP servers.

Hard hooks require provider launch wrapping and verified CLI versions (**agy 1.6.4** and **Claude Code 2.1.197**). An unsupported CLI version, conflicting workspace `.agents` hook/config, or invalid binding blocks controlled startup instead of silently downgrading. Ordinary Antigravity and Claude Code sessions receive no Robots wrapper. Requalify new CLI versions with the [isolated acceptance checks](docs/acceptance.md).

## Temporary access

The workspace lead can delegate temporary capabilities to guarded members on **any of the six engines**. Place the protocol block at the end of the final reply and replace example IDs with the exact values supplied by Robots. A member can request one to three items:

```robots-capability-request
{"capability":"write_paths","scope":["projects/demo/notes.md"],"reason":"Record the page cited by the director","duration":"once"}
```

The lead receives the request and can approve it, narrow its `scope` or shorten its `duration`, or send `deny` with a reason. The member receives the decision in its queue:

```robots-capability-decision
{"requestId":"REQUEST_ID","decision":"approve","duration":"once","note":"Only record the page number"}
```

The lead can also pre-allocate up to three temporary grants directly in a task dispatch:

```robots-task
{"profile":"MEMBER_ID","key":"verify-paper","task":"Check page two and report the source","grants":[{"capability":"mcp_tools","scope":["library:read_page"],"duration":"task"}]}
```

- **Lifecycle**: `once` is spent atomically at admission (even if the operation later fails); `task` ends when the associated work and pending approval replies finish; `session` ends on close or archive. Revoke any active grant immediately from the Team Board.
- **Codex dynamic grants**: Accepts `skills` and exact `mcp_tools` (`sourceId:tool` or `server:tool`) from registered or discovered trusted local sources, verified by SHA-256 on request, approval, and use. Refreshes `skills/extraRoots/set` on catalog queries and turns, and executes temporary MCP calls via `robots_use_grant` in a separate one-tool app-server (even for newly mounted servers). Start a new assignment with a new key if an older thread lacks the dynamic tool.
- **Native dynamic grants**: Supports `write_paths`, `shell_commands`, `web_search`, `subagents`, and `mcp_tools`. Prefer explicit scopes. The protocol can never authorize edits to host configuration, role policy, hook settings, runtime grants, or plugin code.

## Data and trust

The backend runs with the daemon account’s privileges to read local Skill and MCP configuration, launch provider CLIs, and update role profiles and provider aliases. It stores local settings, backups, isolated hook configuration, and private Skill copies under `role-allowlist/`. The authoritative per-agent file is `runtime-grants/<agentId>.json` (`0700`/`0600`). Expired and revoked grants can remain as audit records. Workspace metadata mirrors requests and grants in `robots.capreq.*` and `robots.capgrant.*`, alongside task receipts and reports. Keep these files and backups private.

Prompts, tasks, reasons, decisions, reports, and tool results may pass between the selected providers and their model services. Only enable trusted MCP servers. A revoked tool cannot undo calls already admitted or withdraw returned information. Codex file and shell access still follows the provider’s sandbox. Robots does not isolate other processes running under the same operating-system account.

## Install with a coding assistant

Check out or unpack this project in a permanent directory on the daemon host. Open a terminal-capable coding assistant there and paste this prompt. Approve the Paseo client’s plugin trust dialog when it appears.

```text
Install Robots for Paseo from this directory, including the model picker patch when compatible. Read README.md, verify the manifest ID and the installed Paseo, provider CLI, Python and Node versions. Identify the active daemon and privately back up its configuration and existing Robots policy. Report backup paths only. Preserve profile/provider IDs, sessions, login and grants. Use the official paseo plugin install for this directory and verify plugin status. Use the native addModelPickerFilter API if the client has it. Otherwise follow this README to prepare, install and verify the bundled patch only on its exact supported macOS 0.20.3 build. If a backup exists, check status first. On a mismatch, keep the plugin installed and report why the patch was skipped. Preserve unknown files, system security settings and active sessions, and keep secrets out of output. Report plugin and patch status, backup location, rollback command and any trust or client reopen step I must perform.
```

## Manual installation

Use a POSIX host with private file permissions and file locking. Use Paseo 0.18.2 or later and Python 3.11 or later on the daemon host. Make `paseo`, `python3`, and the chosen provider CLIs available to the daemon. Enable and sign in to each selected provider before choosing a model. Codex is optional for teams using only other providers. The optional macOS patch also needs Node.js. For a custom `PASEO_HOME`, target the same daemon with `--home` or `--host`.

For the exact [v1.11.2 release](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.2), download the archive and `SHA256SUMS`, verify the archive digest against its line in `SHA256SUMS`, unpack it into a permanent directory, and run:

```sh
paseo plugin install "$PWD"
paseo plugin ls codex-role-allowlist --json
```

Trust Robots in the connected client, then open it from the sidebar to initialize the runtime. New installs start with no roles. Codex roles start with empty grants and update the host’s profile and provider bindings. Other roles live in `role-allowlist/native-roles.json` under the daemon home. Back up the host configuration and `role-allowlist/` before updating. Keep the install path, daemon home, and session storage. If updating files in place, reload with `paseo plugin reload codex-role-allowlist`. The checkout includes the optional [robots-manager Skill](skills/robots-manager/SKILL.md).

### Upgrades and rollback

Keep a private copy of the current release, daemon configuration, `role-allowlist/` directory, and team defaults. The installer checks the existing runtime before replacing files and creates a `backup-robots-*` directory for a recognized upgrade. If the installer detects unknown local changes, review the difference first. Reopen affected sessions for base-policy changes. Existing conversations may need a new task key to use dynamic grants.

If you move a role to another provider, create a separate profile. A managed Codex policy entry with `"archived": true` stays available to its existing launcher and disappears from new team choices. Keep the old provider binding. Before downgrading, finish active work, revoke temporary grants, and restore the matching source and compatible role settings. Preserve user edits made after the backup. Older versions may not understand Antigravity roles or archived profiles.

### Codex upgrades

Starting with 1.9.1, the launcher admits a standard Codex version string and verifies the native protocol, configuration sources, discovery switches, and effective Skills/MCP catalogs. Compatible Codex upgrades pass these checks automatically. Unknown source layers, incomplete discovery responses, or unexpected capabilities block the managed operation with a diagnostic.

This checks the native session again when starting or resuming a thread and before model turns. A protocol change can still require a Robots update. Keep the host configuration and Codex session storage when updating. If a required check fails, use a verified Codex version or install a compatible Robots update, then refresh the provider in Paseo. Existing chats use their saved native thread IDs.

### Apply the optional desktop patch yourself

**On stock Paseo 0.20.3, users who want managed roles hidden from the composer model menu must apply the bundled patch themselves.** Installing Robots leaves the desktop app intact. The sidebar, teams, and role isolation work independently of this display change. Clients that expose `addModelPickerFilter` use it automatically. See [Paseo PR #12710](https://github.com/getpaseo/paseo/pull/12710).

Keep a way to reinstall the same official app. Changing app resources affects macOS code-signature verification. Restore the original resources or reinstall the official app if the system declines to launch it. Reopen the client after finishing active work to load the new resources.

```sh
app="/Applications/Paseo.app"
backup="$HOME/Library/Application Support/Robots/patch-backups/picker-0.20.3"
python3 tools/patch_composer_picker.py prepare --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py install --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py status  --app "$app" --output "$backup"
```

Prepare verifies the version, the original JavaScript digest, and both compressed variants before writing a new backup. If the backup already exists, start with `status`. Successful installation shows `patched` for `.js`, `.js.gz`, and `.js.br`. To undo, run the following commands and check all three show `original`:

```sh
python3 tools/patch_composer_picker.py restore --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py status  --app "$app" --output "$backup"
```

An app upgrade may replace the renderer. Prefer the native API on newer builds. The patch refuses unknown builds. Restore a backup only to its matching installation and version.

## Develop and verify

```sh
npm ci --ignore-scripts
npm run typecheck
npm test
python3 tools/package_robots.py
```

Verify the archive from `dist/` with `shasum -a 256 -c SHA256SUMS` in that directory. It includes the plugin, launcher, bilingual documentation, and optional patch. See the [acceptance record](docs/acceptance.md) for environments, steps, and results.
