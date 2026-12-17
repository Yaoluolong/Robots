# Robots

Create teams in Paseo with Codex, Claude Code, GitHub Copilot, OpenCode and Pi. Search roles by name, model, provider or tool. Each role has its own instructions and model settings.

Choose a lead when creating a workspace. By default it delegates only to roles in the same category using the same provider. Explicitly select members to mix providers. A lead can dispatch up to four independent tasks per batch. The team panel shows pending approvals, tasks awaiting a report and reported work. Open a card to inspect the conversation. Members share the working directory.

Use Paseo 0.18.2 or later, Python 3.11 or later and a signed-in CLI for each selected provider on the daemon host. Testing used macOS. Make python3, paseo and the chosen CLIs available to the daemon. Set PASEO_HOME on the daemon for a custom home. The interface supports English and Simplified Chinese. The desktop model picker patch is optional.

Robots reads local Skill and MCP definitions. Saving a managed Codex role updates Paseo profile and provider bindings. A launcher checks source-bound Skills and MCP grants on new and resumed Codex sessions. New Codex roles start with empty grants. Shell access still follows the existing sandbox. Other roles use their provider’s own tools and approvals and are saved under role-allowlist in the daemon home.

Selected providers can receive role descriptions, prompts, tasks, tool output and reports. Workspace metadata holds dispatch and report state, including queued report text. Keep the daemon home and provider session storage across upgrades.
