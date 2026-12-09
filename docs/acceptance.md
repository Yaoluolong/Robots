# Market package acceptance

On 2026-12-09, a dedicated macOS arm64 host running Paseo 0.20.3 installed the unpacked 1.8.0 archive through the Paseo CLI. The host used a fresh daemon home. GPT-6.1-terra with medium reasoning performed the end-to-end checks.

| Check | Observation |
| --- | --- |
| Installation | Plugin reported `running`. The first editor RPC returned zero profiles. |
| Role lifecycle | A new role had a managed provider and zero grants. Reading it again, deleting it and reading the empty list all succeeded. |
| Launcher | The generated provider command returned `codex-cli 0.173.0` for a version probe. |
| Listing images | On an isolated host, six sample roles passed the health check. Selecting Engineering showed only its two roles. Screenshots capture the plugin area with English and Simplified Chinese selected in Paseo. |
| Source tests | TypeScript passed; 80 Python and 31 Node tests passed. The Node tests cover absence of the proposed picker API, revocation, reconnect and cleanup with an outstanding request. |

The upstream picker extension requires a Paseo client that implements [getpaseo/paseo#12710](https://github.com/getpaseo/paseo/pull/12710). The proposed host API passed a Chrome E2E test on macOS at wide and compact viewport sizes, including removal and re-registration. The 0.20.3 installation check covers the released-client fallback. No registry submission or public plugin artifact is needed for these local checks.
