# Robots for Paseo

Manage Codex agent profiles from the Robots sidebar. Set each role's name, instructions, model, reasoning effort, Skills and MCP servers. Choose a team lead when creating a workspace to delegate tasks to other roles in its category.

## Install on a host

Use macOS with the Paseo desktop daemon, Codex CLI 0.173.0, an existing Codex login and Python 3.11 or newer. Ensure the daemon can find `python3`, `codex` and `paseo`. If the daemon uses a custom home, set `PASEO_HOME` on its process.

From a checkout on the host, run:

```sh
paseo plugin install "$PWD"
paseo plugin ls codex-role-allowlist
```

Enable plugins on the host and approve Robots in the client. Click **Robots** at the top of the sidebar, create a role and select its grants. Each managed provider stays bound to its original profile ID on reopen. Keep the original daemon home and Codex session storage during upgrades. On an existing installation, back up the host before switching plugin sources.

## Permissions and compatibility

Robots installs its Python launcher in the daemon user's `role-allowlist` directory. It reads local Skill and MCP definitions and writes role policy and provider configuration there and in the host configuration. The source-bound allowlist controls native Codex discovery and invocation. Shell access follows the existing workspace sandbox. Start with an empty allowlist and add only the tools the role needs.

The sidebar, settings, workspace contributions and launcher use the regular plugin runtime. On clients exposing `addModelPickerFilter`, Robots hides its bound profiles and providers in the composer picker. The active role keeps its own models. On stock Paseo 0.20.3 the picker also lists these roles. No desktop patch is required.

## Develop and verify

```sh
npm ci --ignore-scripts
npm run typecheck
npm test
python3 tools/package_robots.py
```

The registry distribution is designed for a Git source. The manifest, runtime entries, Python helpers and listing images ship in the checkout. There is no runtime dependency installation step. English and Simplified Chinese listing text live in the overview files. The optional `skills/robots-manager` directory contains the Codex management Skill.
