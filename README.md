# Robots for Paseo

![Robots for Paseo](assets/robots-cover.png)

English · [简体中文](README.zh-CN.md)

Give a team of coding agents one goal in [Paseo](https://paseo.sh/). Pick a lead, give each member a job, and track parallel tasks from the **Robots team** panel. Roles can use **Codex, Claude Code, GitHub Copilot, OpenCode or Pi**.

[Walkthrough](#build-a-team) · [Install](#manual-installation) · [Release archive](https://github.com/Yaoluolong/Robots/releases/tag/v1.10.0) · [Verification](docs/acceptance.md)

## Build a team

1. Open **Robots → New Robot**. Choose a provider, select one of its models and describe the role. To switch an existing role to another provider, create a new role.
2. Put the roles in one category. For example, a Claude Code lead can delegate game rules to a Codex designer and test cases to an OpenCode tester. Automatic selection stays within the lead’s provider. Turn on **Select members** and explicitly select the other providers. Clear all selections for a solo lead.
3. Give the lead a goal and acceptance criteria. The lead can send up to four independent tasks in a batch. Assign overlapping edits in sequence because members share the working directory.
4. Open **Robots team** or search for **Robots · Team tasks** in the Command Center. Filter tasks by status, open member chats and check the deliverables. An idle session alone does not confirm a report.

[![Robots role management in Paseo](assets/robots.png)](assets/robots.png)

**Permissions and data.** Only managed Codex roles use the Robots Skills and MCP allowlist. Other roles use their provider’s permissions and approvals. Selected providers may receive role instructions, tasks, reports and tool output. Confirm they can access the project before mixing providers.

## Features

- **Isolate Skills and MCP by Codex role.** Each managed role has its own allowlist. An empty list grants zero access. The launcher binds a saved profile to a unique provider and checks trusted sources by path and digest. A same-named source cannot replace a grant. Authorize an MCP server or narrow the grant to specific tools when the source supports it.
- **Keep native Codex sessions.** The launcher checks the catalog before the first model call on new and resumed managed sessions. An invalid binding or source blocks launch. Roles use the host’s Codex CLI, app-server and existing ChatGPT login. A role can discover and invoke only its authorized native Skills and MCPs. Reopening the session revalidates its grants, including revocations. Direct shell reads of SKILL.md follow the host filesystem permissions and sandbox.
- **Configure a role in one place.** Open Robots in the sidebar. Search by name, category, provider, model, Skill or MCP. Edit the role’s instructions and supported reasoning effort. Search, expand and inspect sources before granting access.
- **Delegate in a workspace.** Select a lead when creating a workspace and describe your goal in the first message. The lead clarifies requirements, assigns members from the same category and receives reports. Follow-ups reuse the task and pending updates can be combined.
- **Use the host language.** Select English or Simplified Chinese in Settings → General → Language. Plugin controls, permissions and configuration diagnostics follow Paseo. Saved role names, categories, prompts and resource identifiers retain their original text. Team instructions and new task reports use the language saved with the workspace draft. Older teams without a saved language keep Chinese reports. Earlier messages keep their original text. Third-party diagnostics can retain their source language.

## Install with a coding assistant

Check out or unpack this project in a permanent directory on the daemon host. Open a terminal-capable coding assistant there and paste this prompt. Approve the Paseo client’s plugin trust dialog when it appears.

```text
Install Robots for Paseo from this directory, including the model picker patch when compatible. Read README.md, verify the manifest ID and the installed Paseo, provider CLI, Python and Node versions. Identify the active daemon and privately back up its configuration and existing Robots policy. Report backup paths only. Preserve profile/provider IDs, sessions, login and grants. Use the official paseo plugin install for this directory and verify plugin status. Use the native addModelPickerFilter API if the client has it. Otherwise follow this README to prepare, install and verify the bundled patch only on its exact supported macOS 0.20.3 build. If a backup exists, check status first. On a mismatch, keep the plugin installed and report why the patch was skipped. Preserve unknown files, system security settings and active sessions, and keep secrets out of output. Report plugin and patch status, backup location, rollback command and any trust or client reopen step I must perform.
```

## Manual installation

Use Paseo 0.18.2 or later and Python 3.11 or later on the daemon host. Make `paseo`, `python3` and the chosen provider CLIs available to the daemon. Enable and sign in to each selected provider before choosing a model. Codex is optional for teams using only other providers. The optional macOS patch also needs Node.js. For a custom PASEO_HOME, target the same daemon with `--home` or `--host`.

For the exact [v1.10.0 release](https://github.com/Yaoluolong/Robots/releases/tag/v1.10.0), check the archive against SHA256SUMS, unpack it into a permanent directory and run these commands there.

```sh
paseo plugin install "$PWD"
paseo plugin ls codex-role-allowlist --json
```

Trust Robots in the connected client, then open it from the sidebar to initialize the runtime. New installs start with no roles. Codex roles start with empty grants and update the host’s profile and provider bindings. Other roles live in `role-allowlist/native-roles.json` under the daemon home. Back up the host configuration and `role-allowlist/` before updating. Keep the install path, daemon home and session storage. If updating files in place, reload with `paseo plugin reload codex-role-allowlist`. The checkout includes the optional [robots-manager Skill](skills/robots-manager/SKILL.md).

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

The archive under dist/ includes the plugin, launcher, bilingual documentation and optional patch. See the [acceptance record](docs/acceptance.md) for environments, steps and results.
