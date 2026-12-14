# Robots

Robots manages Codex agent profiles, their models and reasoning settings, and the Skills and MCP servers each role can use. Open **Robots** at the top of the sidebar. On the New workspace screen you can select a team lead to coordinate other roles in the same category.

Roles run through the host's Codex CLI and app-server. A launcher checks source-bound grants on new and resumed managed sessions. New roles start with empty grants. Members run as separate Paseo agents and report back to the lead.

The tested hosts run macOS with Paseo Desktop 0.19.1, 0.20.3 or 0.21.3, Codex CLI 0.173.0 or 0.177.4, Python 3.11 or newer, and an existing Codex login. Make python3, codex and paseo available to the daemon. For a custom daemon home, set PASEO_HOME on the daemon process. Opening Robots for the first time creates its runtime and policy under that home. No preconfigured roles or desktop modifications are required.

The backend reads local Skill and MCP configuration to list candidates. Saving a role updates the host's Codex provider and Paseo profile configuration. Agent prompts and tool results use the configured provider connection. Role grants control native discovery and invocation. Files readable by the agent's shell remain readable under its existing sandbox. Role editing, permission controls, team selection and configuration diagnostics follow Paseo’s English or Simplified Chinese language setting. On supported clients, the composer picker hides managed profiles while retaining the active role’s models. For the stock 0.20.3 model menu, users can apply the optional desktop patch documented in the README.

During a Paseo upgrade, keep the same daemon home, Codex session storage and login. Robots revalidates the original provider binding on reopen. Version 1.7.1 accepts an identical launch wrap on replay and can check an up-to-date runtime while a profile edit holds the installation lock. A conflicting wrap blocks the managed session.

Codex upgrade compatibility follows native configuration and catalog checks. A standard new version can run when those checks pass. Unverifiable sources or capabilities block the managed operation and can require an adapter update.
