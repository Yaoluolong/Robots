# Robots for Paseo

![Robots for Paseo](assets/robots-cover.png)

English · [简体中文](README.zh-CN.md)

Give a team of coding agents one goal in [Paseo](https://paseo.sh/). Pick a lead, give each member a job, and track parallel tasks from the **Robots team** panel. Roles can use **Codex, Antigravity, Claude Code, GitHub Copilot, OpenCode or Pi**.

[Walkthrough](#build-a-team) · [Install](#manual-installation) · [Release archive](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.0) · [Verification](docs/acceptance.md)

## Build a team

1. Open **Robots → New Robot**. Choose a provider, select one of its models and describe the role. To switch an existing role to another provider, create a new role.
2. Put the roles in one category. For example, a Claude Code lead can delegate game rules to a Codex designer and test cases to an OpenCode tester. Automatic selection stays within the lead’s provider. Turn on **Select members** and explicitly select the other providers. Save default members on the lead to reuse a mixed roster. Clear all selections for a solo lead.
3. Give the lead a goal and acceptance criteria. The lead can send up to four independent tasks in a batch. Assign overlapping edits in sequence because members share the working directory.
4. Open **Robots team** or search for **Robots · Team tasks** in the Command Center. Filter tasks by status, open member chats and check the deliverables. An idle session alone does not confirm a report.

[![Robots role management in Paseo](assets/robots.png)](assets/robots.png)

The screenshot shows the v1.10.0 role editor with sample data. In v1.11.0, choose a native role to configure guardrails, or open the team board to review requests, decisions and active grants. Check each [provider’s enforcement limits](#permissions) before assigning sensitive work.

## Features

- **Isolate Skills and MCP by Codex role.** Each managed role has its own allowlist. An empty base list grants no Skills or MCP tools by default. The launcher binds a saved profile to a unique provider and checks trusted sources by path and digest. A same-named source cannot replace a grant. Authorize an MCP server or narrow the grant to specific tools when the source supports it.
- **Keep native Codex sessions.** The launcher checks the catalog before the first model call on new and resumed managed sessions. An invalid binding or source blocks launch. Roles use the host’s Codex CLI, app-server and existing ChatGPT login. A role can discover and invoke only its authorized native Skills and MCPs. Reopening the session revalidates its grants, including revocations. Direct shell reads of SKILL.md follow the host filesystem permissions and sandbox.
- **Configure a role in one place.** Open Robots in the sidebar. Search by name, category, provider, model, Skill or MCP. Edit the role’s instructions and supported reasoning effort. Search, expand and inspect sources before granting access.
- **Delegate in a workspace.** Select a lead when creating a workspace and describe your goal in the first message. The lead clarifies requirements, assigns members from the same category and receives reports. Follow-ups reuse the task and pending updates can be combined.
- **Use the host language.** Select English or Simplified Chinese in Settings → General → Language. Plugin controls, permissions and configuration diagnostics follow Paseo. Saved role names, categories, prompts and resource identifiers retain their original text. Team instructions, new task reports and approval notices use the language saved with the workspace draft. Older teams without a saved language keep Chinese reports. Earlier messages keep their original text. Third-party diagnostics can retain their source language.

## Permissions

| Provider | What Robots checks |
| --- | --- |
| Codex | `codex-launcher` checks role-bound Skills and MCP servers in `policy.json`. New roles start with empty grants. |
| Antigravity, Claude Code | `hard-hook` checks each tool invocation in guarded Robots sessions. A per-agent `launchWrap` installs a private `PreToolUse` hook through agy's `--gemini-dir` or Claude's `--settings`. |
| GitHub Copilot, OpenCode, Pi | `permission-gate` checks `agent.permission.before` events. Tools the provider runs without requesting approval are outside this gate. |

For Codex, review the source path and digest before granting a Skill or MCP tool in the editor. Prefer a tool subset. A server-level grant can expose every tool the server enables. Use the local [Robots manager](skills/robots-manager/SKILL.md) to inspect the catalog or run `python3 skills/robots-manager/scripts/robots.py list`.

Other roles live in `native-roles.json`. Enable their guardrails individually. Specify relative write patterns, read-only commands, web search, subagent access and trusted MCP tools. For example, a writer might have `projects/*/narration-draft.md` and a reviewer `projects/*/reviews/*.notes.md`. Each wildcard stays within one path segment. Commands match whole argument tokens. Redirection, chaining, arbitrary interpreters, symlink escapes and unrecognized operations are refused by the policy. Grant specific `server:tool` entries whenever possible. The native list does not install or start an absent server.

The hard hooks require provider launch wrapping. The verified versions are agy 1.6.4 and Claude Code 2.1.197. An unsupported CLI version, conflicting launch settings or an invalid binding blocks controlled startup. Unknown actions, missing grant data and hook handler failures produce denials. Ordinary Antigravity and Claude Code sessions receive no Robots wrapper. Requalify new CLI versions with the [isolated acceptance checks](docs/acceptance.md).

## Temporary access

The lead can delegate temporary capabilities to guarded members on any of the six engines. Each protocol block goes at the end of the sender's final reply. Replace the example IDs with the exact values supplied by Robots. A member can request one to three items.

```robots-capability-request
{"capability":"write_paths","scope":["projects/demo/notes.md"],"reason":"Record the page cited by the director","duration":"once"}
```

The lead receives the request and can approve it, reduce its scope or duration, or send `deny` with a reason. The member receives the decision in its queue.

```robots-capability-decision
{"requestId":"REQUEST_ID","decision":"approve","duration":"once","note":"Only record the page number"}
```

The lead can also include up to three grants in a task.

```robots-task
{"profile":"MEMBER_ID","key":"verify-paper","task":"Check page two and report the source","grants":[{"capability":"mcp_tools","scope":["library:read_page"],"duration":"task"}]}
```

- **Once** is spent when the check admits an operation, including an operation that later fails. **Task** lasts until the associated work and pending approval replies finish. **Session** ends on close or archive. Use the team board to revoke active grants. Revocation affects future checks.
- Codex accepts `skills` and `mcp_tools` from registered or discovered trusted local sources. Use a source ID or an unambiguous Skill name, or an exact `sourceId:tool` or `server:tool`. Robots verifies SHA-256 pins on request, approval and use. It refreshes `skills/extraRoots/set` on catalog queries and turns. The member can call `robots_use_grant` with `capability`, `target` and MCP `arguments`. Temporary MCP calls use a separate app-server containing only that tool, even for newly mounted servers. Start a new assignment with a new key if an old thread lacks the dynamic tool.
- Native roles can request `write_paths`, `shell_commands`, `web_search`, `subagents` and `mcp_tools`. Prefer explicit queries and subagent tool names. Empty scopes for search or subagents cover all delegable actions in that category. The protocol cannot authorize changes to host configuration, role policy, hook settings, runtime grants or plugin code.

## Data and trust

The backend reads local Skill and MCP configuration, starts provider CLIs and updates role profiles and provider aliases. It stores local settings, backups, isolated hook configuration and private Skill copies under `role-allowlist/`. The authoritative per-agent file is `runtime-grants/<agentId>.json`. Expired and revoked grants can remain as audit records. Workspace metadata mirrors requests and grants in `robots.capreq.*` and `robots.capgrant.*`, alongside task receipts and reports. Keep these files and backups private.

Prompts, tasks, reasons, decisions, reports and tool results may pass between the selected providers and their model services. Only enable trusted MCP servers. A revoked tool cannot undo calls already admitted or withdraw returned information. Codex file and shell access still follows the provider's sandbox. Robots does not isolate other processes running under the same operating-system account.

## Install with a coding assistant

Check out or unpack this project in a permanent directory on the daemon host. Open a terminal-capable coding assistant there and paste this prompt. Approve the Paseo client’s plugin trust dialog when it appears.

```text
Install Robots for Paseo from this directory, including the model picker patch when compatible. Read README.md, verify the manifest ID and the installed Paseo, provider CLI, Python and Node versions. Identify the active daemon and privately back up its configuration and existing Robots policy. Report backup paths only. Preserve profile/provider IDs, sessions, login and grants. Use the official paseo plugin install for this directory and verify plugin status. Use the native addModelPickerFilter API if the client has it. Otherwise follow this README to prepare, install and verify the bundled patch only on its exact supported macOS 0.20.3 build. If a backup exists, check status first. On a mismatch, keep the plugin installed and report why the patch was skipped. Preserve unknown files, system security settings and active sessions, and keep secrets out of output. Report plugin and patch status, backup location, rollback command and any trust or client reopen step I must perform.
```

## Manual installation

Use a POSIX host with private file permissions and file locking. Use Paseo 0.18.2 or later and Python 3.11 or later on the daemon host. Make `paseo`, `python3` and the chosen provider CLIs available to the daemon. Enable and sign in to each selected provider before choosing a model. Codex is optional for teams using only other providers. The optional macOS patch also needs Node.js. For a custom PASEO_HOME, target the same daemon with `--home` or `--host`.

For the exact [v1.11.0 release](https://github.com/Yaoluolong/Robots/releases/tag/v1.11.0), download the archive and SHA256SUMS, verify the archive digest against its line in SHA256SUMS, unpack it into a permanent directory and run these commands there.

```sh
paseo plugin install "$PWD"
paseo plugin ls codex-role-allowlist --json
```

Trust Robots in the connected client, then open it from the sidebar to initialize the runtime. New installs start with no roles. Codex roles start with empty grants and update the host’s profile and provider bindings. Other roles live in `role-allowlist/native-roles.json` under the daemon home. Back up the host configuration and `role-allowlist/` before updating. Keep the install path, daemon home and session storage. If updating files in place, reload with `paseo plugin reload codex-role-allowlist`. The checkout includes the optional [robots-manager Skill](skills/robots-manager/SKILL.md).

### Upgrades and rollback

Keep a private copy of the current release, daemon configuration, `role-allowlist/` directory and team defaults. The installer checks the existing runtime before replacing files and creates a `backup-robots-*` directory for a recognized upgrade. If the installer detects unknown local changes, review the difference first. Reopen affected sessions for base-policy changes. Existing conversations may need a new task key to use dynamic grants.

If you move a role to another provider, create a separate profile. A managed Codex policy entry with `"archived": true` stays available to its existing launcher and disappears from new team choices. Keep the old provider binding. Before downgrading, finish active work, revoke temporary grants and restore the matching source and compatible role settings. Preserve user edits made after the backup. Older versions may not understand Antigravity roles or archived profiles.

### Codex upgrades

Starting with 1.9.1, the launcher admits a standard Codex version string and verifies the native protocol, configuration sources, discovery switches and effective Skills/MCP catalogs. Compatible Codex upgrades pass these checks automatically. Unknown source layers, incomplete discovery responses or unexpected capabilities block the managed operation with a diagnostic.

This checks the native session again when starting or resuming a thread and before model turns. A protocol change can still require a Robots update. Keep the host configuration and Codex session storage when updating. If a required check fails, use a verified Codex version or install a compatible Robots update, then refresh the provider in Paseo. Existing chats use their saved native thread IDs.

### Apply the optional desktop patch yourself

**On stock Paseo 0.20.3, users who want managed roles hidden from the composer model menu must apply the bundled patch themselves.** Installing Robots leaves the desktop app intact. The sidebar, teams and role isolation work independently of this display change. Clients that expose addModelPickerFilter use it automatically. See [Paseo PR #12710](https://github.com/getpaseo/paseo/pull/12710).

Keep a way to reinstall the same official app. Changing app resources affects macOS code-signature verification. Restore the original resources or reinstall the official app if the system declines to launch it. Reopen the client after finishing active work to load the new resources.

```sh
app="/Applications/Paseo.app"
backup="$HOME/Library/Application Support/Robots/patch-backups/picker-0.20.3"
python3 tools/patch_composer_picker.py prepare --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py install --app "$app" --output "$backup"
python3 tools/patch_composer_picker.py status  --app "$app" --output "$backup"
```

Prepare verifies the version, the original JavaScript digest and both compressed variants before writing a new backup. If the backup already exists, start with status. Successful installation shows patched for .js, .js.gz and .js.br. To undo, run the following commands and check all three show original.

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

Verify the archive from `dist/` with `shasum -a 256 -c SHA256SUMS` in that directory. It includes the plugin, launcher, bilingual documentation and optional patch. See the [acceptance record](docs/acceptance.md) for environments, steps and results.
