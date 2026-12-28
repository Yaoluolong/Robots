# Acceptance record

## Robots 1.11.2 · 2026-12-28

TypeScript and all 132 Python and 82 Node tests passed. The release archive ran on an isolated Paseo 0.22.4 daemon. The real web client was checked in dark mode at 390 × 640 and 1200 × 800.

On the compact layout, the Edit team action opened a dialog with the lead picker and roster. The selected lead’s full label wrapped across three visible lines and fit within its ancestors’ clipping bounds. Both layouts preselected all 14 eligible members in the synthetic team, scrolled to the final member, and preserved a manual deselection after closing and reopening the dialog. The workspace creation control was reachable after the dialog closed.

## Robots 1.11.1 · 2026-12-28

TypeScript and all 132 Python and 82 Node tests passed. The release archive loaded on an isolated macOS Paseo 0.22.4 daemon and reported the plugin running.

The team picker checks covered preselecting eligible roles across providers in the chosen category, switching teams, reopening a draft, and applying a saved roster. In the Paseo 0.22.4 web client, the list scrolled to the last member at 390 × 640 and 1200 × 800. Follow-up screenshots showed that at 390 × 640, the host form could place the wrapped lead label above the visible viewport. The compact team dialog in 1.11.2 addresses that case.

## Robots 1.11.0 · 2026-12-28

The release candidate was tested on macOS with Paseo 0.22.4, agy 1.6.4, Claude Code 2.1.197 and Codex CLI 0.180.0. Each daemon test used a separate temporary home, workspace and port. The screenshots remain the published examples from earlier versions.

### Reproducible checks

Run the commands under [Develop and verify](../README.md#develop-and-verify) from the source checkout. TypeScript passed. The shared client audit found zero direct DOM uses outside the existing web adapter. All 132 Python and 82 Node tests passed. Tests cover malformed policy and request inputs, concurrent one-use consumption, scope and duration narrowing, trusted-source digests, task completion, session close, archive, explicit revocation, bilingual diagnostics and the model picker.

The original v1.10.0 archive matched its published checksum and the corresponding Git tag. The installer upgraded all 39 runtime files to the 50-file bundle with the original policy, source list, role definitions, host settings and rollback commands preserved. A deliberately modified program stopped the upgrade before the first replacement. A repeat install left the updated files unchanged.

### Integration checks

- **Antigravity.** A live ACP session loaded an isolated `config/hooks.json` via `--gemini-dir`. Probes observed `PreToolUse` for `write_file`, `edit_file`, `run_command`, `search_web`, `invoke_subagent` and `call_mcp_tool`. Returning a process error could fall back to provider behavior. Robots emits a structured denial with a successful hook exit and blocks incompatible launches. The guarded workflow exercised refusal, a lead decision, single-use access, denial, explicit revocation, task expiry and protected paths. An ordinary session stayed outside the wrapper.
- **Claude Code.** The installed CLI ran against a local model fixture with isolated `--settings`. Checks covered denied writes, shell and search actions, batched requests, single use, denial, revocation and an ordinary control session.
- **Codex.** The native app-server and a temporary Paseo team used local model and MCP fixtures. Checks covered pinned skill discovery, additional tools on existing and new servers, altered sources, a narrowed approval, one-use consumption and revocation.
- **GitHub Copilot, OpenCode and Pi.** Simulated `agent.permission.before` events used the real grant store. Providers may execute actions without submitting a permission request. These tests establish the behavior of the gateway only.
- **Team and interface.** Isolated daemon tests covered parallel dispatch, excluded members, report receipts, duplicate suppression, queued reports and reload. React component tests exercised English and Simplified Chinese controls, decision history, navigation to the lead and revocation.

The provider tests require a configured host and isolated fixtures. They are separate from the published unit tests. Guardrails govern future admissions in supported paths. They cannot reverse earlier actions, govern unrelated applications under the same account or replace provider sandboxing.

## Robots 1.10.0 · 2026-12-17

The release archive was unpacked and installed on an isolated macOS Paseo 0.21.5 daemon. The plugin reported running. The editor RPC created and updated roles for Claude Code, GitHub Copilot, OpenCode and Pi. The isolated Python team preflight loaded all four roles. Workspace creation rejected an unavailable Claude lead. English and Simplified Chinese screenshots show a new role in the Paseo web client with sample data.

TypeScript and 136 regression tests passed (91 Python, 45 Node). Simulated dispatch covered same-provider defaults, explicit cross-provider selection, parallel assignments, nested model IDs, per-role session routing, reporting and stale receipts. The tests did not send prompts to external models. Provider sign-in, model availability and actual tool approvals depend on the installed CLI and account.

The installer upgraded a copy of the public v1.9.1 runtime while preserving the sample policy, sources and rollback commands. The Codex launcher and its capability checks are unchanged.

## Robots 1.9.1 · 2026-12-14

Version strings now identify the Codex binary. Admission depends on the native configuration sources, discovery controls and effective capability catalogs. Standard later version strings enter the same verification path. Missing discovery data and unknown configuration layers, including disabled unknown layers, fail with a diagnostic.

GPT-6.1-terra at medium reasoning exercised the real Codex 0.177.4 app-server. A second run used a wrapper that reported `codex-cli 0.999.0` only for `--version` and executed the same real binary for all other requests. Both runs completed native initialization, model and Skill discovery, a real pinned MCP call and a model turn returning `E2E_TURN_OK`. This verifies removal of version-number rejection; the simulated version is not a claim of testing a future Codex implementation.

Changing an authorized source blocked the managed operation. Restoring its original bytes allowed it again. An empty-role policy resumed the old thread with no authorized Skills or MCPs and rejected direct invocations. Restoring the granted role allowed its MCP call on resume.

The unpacked 1.9.1 archive installed into an isolated Paseo 0.21.3 daemon home and reported running. Its real role editor read RPC returned zero profiles, 194 candidates and no warnings. A 1.9.0 runtime copy upgraded with its synthetic persisted role identity and policy unchanged.

TypeScript and all 86 Python and 34 Node tests passed. Regression tests cover version identity, admission failure on incompatible capabilities, missing Skill identity/enabled state, missing effective configuration and an unknown disabled source layer.


## Codex 0.177.4 compatibility fix · 2026-12-14

The installed Codex upgraded to 0.177.4 while the launcher accepted only 0.173.0. The actual role entry point and Paseo's provider model request both reproduced the version error before the fix. The launcher now also accepts the tested 0.177.4 version. Unsupported versions report their actual value and the tested versions. Native source, Skill and MCP validation still runs on launch and resume.

GPT-6.1-terra at medium reasoning performed actual native-session E2E against Codex 0.177.4 and Paseo 0.21.3 client initialization. Initialization with goals enabled, model listing, Skills listing and thread creation succeeded. An authorized local Skill appeared, and a real pinned MCP call returned `E2E_MCP_OK`. The empty-role policy resumed the same thread, exposed no MCP and rejected a direct call. The allowed role could resume and invoke its MCP again. A real model turn completed with `E2E_TURN_OK`. Test processes and temporary authentication links were cleaned up.

TypeScript and all 83 Python and 34 Node tests passed. The real installed unit-test provider returned its nine models after refreshing its cached availability error.


## Robots 1.9.0 · 2026-12-09

**Environment.** macOS, released Paseo Desktop 0.20.3 web assets, real isolated Paseo daemon, Codex CLI 0.173.0. GPT-6.1-terra at medium reasoning operated the browser. The fixture used its own host state, sample roles and temporary Codex home. This run exercised the plugin UI and installer. It did not rerun model turns or change production sessions.

### English and Simplified Chinese UI

1. Connect the released client to the isolated daemon and trust Robots. Switch between English and 简体中文 under Settings → General → Language.
2. In each language, create a new Robot. Search and expand the Skills and MCP lists, grant a sample of each, then save. Reopen the role, revoke both permissions and grant replacements.
3. In the source registration form, submit a test Skill path that does not exist. Check the translated explanation and its underlying error class. In New workspace, select a team lead and return to a standard workspace.

| Check | English | 简体中文 |
| --- | --- | --- |
| Create | Saved **Bilingual QA** with `architecture` and `sample-docs`. | Saved **中文验收** with `product-strategy` and `sample-docs`. |
| Edit and revoke | Renamed to **Bilingual QA edited**, replaced the original grants with `test-planning` and `sample-search`. The replacements survived reload. | Renamed to **中文验收编辑**, replaced the original grants with `test-planning` and `sample-search`. The switches showed the saved grants and saving again was disabled. |
| Register an invalid Skill | “Could not read or save the role. Check the policy and source files (FileNotFoundError).” | “无法读取或保存角色配置，请检查策略和来源文件（FileNotFoundError）” |
| Select a lead | Product → Atlas showed **Team lead: Product · Atlas**. Switching back showed **Standard workspace**. | Product → Nova showed **负责人：Product · Nova**. Switching back showed **普通工作区**. |

Both error presentations retained the Paseo diagnostic identifiers `plugin.rpc.invoke.request` and `handler_error`. Role names, category names and tool identifiers above are sample data.

### Optional model picker patch

The tester served the patched desktop assets to a separate browser connected to the same test daemon. In a standard workspace, the native menu showed Claude and Codex, omitted managed profiles and accepted GPT-6.2-Sol. Selecting the Engineering lead Orion restored its GPT-6.1 Terra model. The menu showed Codex · Robot and the role's model choices. Selecting GPT-6.2-Astra kept Orion as lead.

On an isolated copy of the app resources, the prepare → install → status → install → restore → status sequence succeeded. Introducing an unexpected gzip resource caused installation to refuse the change. With the final patch, all three resources returned to original. The restored JavaScript SHA-256 was `f2adff62517a01566f344bf7d87ee633b6ac7d1f6d24a2142f55710ba55eaf0f`. The signed production desktop was left in place.

### Installer and regression checks

TypeScript passed. All 80 Python tests and 34 Node tests passed. Coverage includes localized RPC diagnostics, English team instructions and report merging. We also upgraded copies of the previous installed runtime and the 1.8.0 project runtime with a synthetic persisted binding and grants. The installer kept their policy and source files byte-for-byte.

## Robots 1.8.0

On 2026-12-09, a dedicated macOS arm64 host running Paseo 0.20.3 installed the unpacked 1.8.0 archive through the Paseo CLI. The host used a fresh daemon home. GPT-6.1-terra with medium reasoning performed the end-to-end checks.

| Check | Observation |
| --- | --- |
| Installation | Plugin reported `running`. The first editor RPC returned zero profiles. |
| Role lifecycle | A new role had a managed provider and zero grants. Reading it again, deleting it and reading the empty list all succeeded. |
| Launcher | The generated provider command returned `codex-cli 0.173.0` for a version probe. |
| Listing images | On an isolated host, six sample roles passed the health check. Selecting Engineering showed only its two roles. Screenshots capture the plugin area with English and Simplified Chinese selected in Paseo. |
| Source tests | TypeScript passed; 80 Python and 31 Node tests passed. The Node tests cover absence of the proposed picker API, revocation, reconnect and cleanup with an outstanding request. |

The upstream picker extension requires a Paseo client that implements [getpaseo/paseo#12710](https://github.com/getpaseo/paseo/pull/12710). The proposed host API passed a Chrome E2E test on macOS at wide and compact viewport sizes, including removal and re-registration. The 0.20.3 installation check covers the released-client fallback. No registry submission or public plugin artifact is needed for these local checks.
