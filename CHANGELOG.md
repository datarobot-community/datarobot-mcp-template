# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased Changes

## 11.15.0

### Upgrading a project from 11.14

This release changes what the server runs on. The steps to take it into an existing project are in [docs/datarobot-mcp/upgrading.md](docs/datarobot-mcp/upgrading.md).

A project that stays on 11.14 or older needs a version of the "[DataRobot] Python 3 MCP" execution environment built before November 2026. Newer versions run a Python those projects do not accept, and from this release they hold no `datarobot_genai` library, so an older project cannot start on them. Pin a version in its `.env`: the README says which, under "A project that stays on the old version".

### Added
- `LICENSE`: the Apache License 2.0 the source files and the package already name. The README's licence link pointed at a file that did not exist.
- Extension points, so a project adds to the server from its own files in `dr_mcp/app/` instead of editing `dr_mcp/mcp_core`: `create_mcp_server(http_middleware=[...])` for your own HTTP middleware, `@dr_mcp_route` for your own HTTP routes (new `app/routes/` folder, mounted under the URL prefix like the server's routes; a route on a path and method the server already serves stops the start), `server.run(uvicorn_config={...})` for web server settings other than host, port and log level, and `dr_mcp_prompt`, `dr_mcp_resource`, `PromptInitArguments` and `ResourceInitArguments` importable from `datarobot_genai_mcp.drmcp`. See `docs/datarobot-mcp/extending_the_server.md`.
- The `datarobot-mcp` command serves DataRobot's packaged tools over stdio for one user, with `DATAROBOT_TOKEN_COMMAND` and `DATAROBOT_API_TOKEN_FILE` token sources. It runs with `uvx` from the public template: the latest release, or a release tag. The package installs the same command as `datarobot-genai-mcp` too, the name `uvx` runs by default, so the line is `uvx "datarobot-genai-mcp[drmcp-builtin] @ git+..."` with no `--from` and no command name; naming the command (`--from "..." datarobot-mcp`) still works. With `--check` it serves nothing: it checks the credential with DataRobot, loads the tools, prints both results and exits, which also takes the slow first load of the libraries off a client's first start. The user's tool deployments and Prompt Management prompts are opt-in (`--dynamic-tools`, `--dynamic-prompts`), and so are the Workload API tools (`--workload-tools`), which need a GenAI Builder or Agentic Builder seat license. See `dr_mcp/mcp_core/docs/packaged-server.md`, which starts with what to install on macOS and Linux (`uv` and `git`) and how to run it without `uv`.
- The start banner shows the project's version (the version in `dr_mcp/pyproject.toml`; in the template itself, the release number) as its title, with the server code's version as a row. With no project file, or the placeholder `0.0.0` of a project made from the component, it shows the server code's version as before.
- Every DataRobot and connector tool tells the client what it does to its data, through MCP's tool annotations: `readOnlyHint` for a tool that only reads (59 of the 99), and `destructiveHint` for one that can change or remove something that exists (21; the other 19 only add something new). A client uses them to decide when to ask the user before it runs a tool. Your own tools take the same `annotations` on `@dr_mcp_tool`; see `docs/datarobot-mcp/custom_tools.md`. `datarobot-genai-mcp` is 0.1.1 with this.
- Server switches (`native_tool_types`, `enable_dynamic_tools`, `enable_dynamic_prompts`, `enable_lineage_sync`, `packaged_tools`) and server-wide defaults for the `x-datarobot-mcp-*` filter headers.
- Lean extras: `[drmcp]` is the server framework alone; `[drmcp-builtin]` adds DataRobot's own tools; `[drtools-datarobot]` and `[drtools-connectors]` split the tool library, and `[drtools-websearch]` is the web search part of `[drtools-connectors]` (Tavily and Perplexity, without the Google Drive PDF reader); `[drtools]` is all of it.
- `dr` CLI setup offers every tool family the server ships: DataRobot docs, Use Cases, Vector databases, Workloads and Files join the existing ones, and the deployment passes their `ENABLE_*_TOOLS` flags. OAuth tool hints say each call brings the caller's provider token.
- Python 3.14 and 3.15 support: `datarobot-genai-mcp`, `dr_mcp` and `infra` accept Python 3.11–3.15 and CI tests all five. `pyarrow` is no longer capped below 24 (26 is the first with 3.15 wheels), `polars` moves to 2.1 (1.x breaks on 3.15), and infra's `litellm` and other native packages are upgraded to versions with 3.15 wheels.

### Changed
- The MCP server code is plain source inside the app, at `dr_mcp/mcp_core`, so nothing is built or committed for it to travel: a local `uv sync` puts the folder on the import path, a Docker image and a workload copy it, and a serverless custom model gets it as one archive (`mcp_core.zip`, packed by `pulumi up` because a custom model holds at most 100 files) that `start_server.sh` unpacks. The app declares the code `package = false`, so every `uv sync` installs third-party packages only and needs just `pyproject.toml` and `uv.lock`, which is all DataRobot's own workload build has. On the Python 3 MCP execution environment a server starts without reaching a package index. On a workload DataRobot builds from the bundle, `start_server.sh` uses the venv that build made, so nothing is installed at start. The code's linters run in the app's environment, on the versions the app ships (`task dr_mcp:lint-core`); the template's own tests of the code are not copied into projects made from it. The README's section "The MCP server code" explains it.
- Added `dr_mcp/mcp_core`: the MCP server code (`drmcp`, `drmcpbase`, `drmcputils`, `drtools`) moved from `datarobot-genai` 0.34.1 into the template, imported as `datarobot_genai_mcp`. `drmcp` is the template's server; the other three are also what DataRobot's hosted MCP server runs, and a test keeps them from importing `drmcp`.
- `dr_mcp` now runs on the MCP server code in `dr_mcp/mcp_core` (`datarobot-genai-mcp[drmcp,drtools]`) instead of `datarobot-genai[drmcp]`, with the same tools. Custom tools import from `datarobot_genai_mcp.drmcp`.
- Upgraded to FastMCP 4 (`fastmcp>=4.2.5,<5`) and the MCP Python SDK 2.x: SDK models use snake_case attributes (`structured_content`, `is_error`, `input_schema`); the streamable-HTTP client takes an `httpx2` client; a deployment tool's `deployment_id` moved from its annotations to its `_meta`.
- A tool, prompt or resource module of your project that still imports a name from before this release (`datarobot_genai`, `fastmcp.tools.tool`, `fastmcp.prompts.prompt`, `fastmcp.resources.resource`, `mcp.server.fastmcp`) stops the server at start with the line to change. Any tool, prompt, resource or route file of the project's own that cannot be imported now stops the start too, naming the file, the missing module or name, and what to change.
- Every image built from `dr_mcp/Dockerfile` starts through `start_server.sh` (its `CMD`), the same path a deployment on a pinned execution environment takes. On an image the script finds every package already installed and needs no network.
- `catalog_query_datastore` runs one read-only `SELECT` (it may start with `WITH`) and refuses anything else before it is sent: another kind of statement, more than one statement, or a `SELECT` that writes (`INTO`, `FOR UPDATE`, a `DELETE` inside a `WITH`). The check reads the words of the statement, so the connection's own permissions remain the real limit.
- Deployment tools use the caller's own credential (API key or IdP token) instead of the key the server registered with, so a caller needs their own access to the deployment.
- The MCP server keeps running when its own DataRobot key is rejected: dynamic tool and prompt registration and the lineage sync are each best effort (`MCP_LINEAGE_ENABLED=false` turns lineage off), and failures are logged by type and status only.
- `Authorization: Token <key>` is accepted, and `otel_exporter_otlp_headers` is kept out of the logged config.
- Every route of the served app, MCP and REST, answers with or without a trailing slash, also under `URL_PREFIX`, and the tests now build the exact app `run` serves.
- The `dr_mcp` Docker image moves to Python 3.15 and enforces FIPS 140-3: OpenSSL's legacy provider is removed from the image's config, `cryptography` builds from source against the image's FIPS OpenSSL, the build fails unless FIPS mode is on and MD5 is refused for security use, and DataRobot's crypto guard (`dr_mcp/fips/`, the same files as the Python 3 MCP execution environment) halts the server when the crypto module fails or FIPS mode is off (`DATAROBOT_FIPS_ENFORCE=true`). The base image is a `BASE_IMAGE` build arg. A project that installs system packages puts its `apk add` above the `fix-openssl-cnf.sh` step in the Dockerfile: `apk` cannot read its package index after it.
- No execution environment has to be pulled: when `DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT` names a platform environment this DataRobot doesn't have (an older or air-gapped install), the environment is built from `dr_mcp/Dockerfile`, as when the variable is empty. The default no longer falls back to the 3.11 GenAI Agents environment.
- Where a DataRobot installation has no `executionEnvironments` API, deploy a Workload built from the app's own Dockerfile (`ENABLE_MCP_ON_WORKLOAD_API=true`, `MCP_WORKLOAD_DOCKERFILE_PATH=Dockerfile`, the default): that route never calls it. The README's "Common issues" says so.
- Pinned-EE deploys always run the bundle's own dependencies: `start_server.sh` syncs the bundle's `uv.lock` and refuses to start if the sync fails, generated-Dockerfile workloads start through it, and the `dr` CLI no longer pins an execution environment version (empty resolves the latest).
- `dr_mcp` and `datarobot-genai-mcp` need Python 3.11.5 or newer (was 3.11.0): the patched `soupsieve` that the CVE policy requires does not install on 3.11.0 to 3.11.4.
- `pulumi up` stops with a message when `dr_mcp/mcp_core` is missing, and warns when a custom model bundle holds more than the 100 files a custom model takes.
- The `dr` CLI setup no longer insists on `SESSION_SECRET_KEY`: the prompt is optional, since the MCP server does not read it.

### Removed
- Removed authorization-context injection (the `x-datarobot-authorization-context` header): no auth-context middleware, contextvar or header forwarding to deployment tools, and it is no longer a source of the caller's DataRobot key. Connector tools (Jira, Confluence, Google Drive, Microsoft Graph) get their provider token from the `x-datarobot-<provider>-access-token` header. `okta-client-python` and `datarobot[auth]` are no longer installed. DataRobot agents that send only that context get no token for these tools, which are off by default. An agent that relied on the context for these tools sends the provider token itself (`x-datarobot-jira-access-token`, `-confluence-`, `-google-drive-`, `-microsoft-graph-`). `SESSION_SECRET_KEY` only signed that context, so a deploy no longer requires it.
- Five doc files at the top of `docs/` (`custom_tools.md`, `deployment_info_tools.md`, `dynamic_tool_registration.md`, `mcp_client_setup.md`, `mcp_server_architecture.md`). They described a layout this template left long ago; the current ones are in `docs/datarobot-mcp/`, which now also shows what a feature flag file looks like.

### Fixed
- A tag scope (`MCP_OAUTH_TAG_SCOPES_<TAG>`) now also guards DataRobot's packaged tools mounted into the server: a token without the scope gets 403 when it calls one.
- When dynamic tool or prompt registration or the MCP lineage sync fails at start, the warning now includes the error's message (with secrets removed) and what to do, and the traceback is logged at debug level.
- `DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT` set to a name that no environment on this DataRobot has, and that is not one of DataRobot's own environments, now stops the deploy with an error saying how to fix it, instead of building from the Dockerfile. A DataRobot environment this installation lacks still builds.
- `DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT` set to your own environment's name now finds that environment by exact name and uses its id; before, the name was sent to DataRobot as an id and the deploy failed. A name that contains a platform name (such as `Team Python 3 MCP`) finds its own environment first. Where several environments share the name, the one created last is used, as the warning says.
- `dr task run dr_mcp:test` and `dr_mcp:integration` pass in a project that has no tests yet: they run the test folders that exist and say where to add the first test. A project made from the public template has no `app/tests/` folder, and the task failed on it.
- On Python 3.15 the server code asks for `pyarrow` 26 or newer, the first release with wheels for it. A project or server that had an older `pyarrow` locked kept it and then had to build it from source.
- The error for a deployment whose `/info/` metadata has no `input_schema` now names that field (it said `inputSchema`, which the server never reads).
- Fixed in `datarobot-genai-mcp` (both came from `datarobot-genai`): refreshing dynamic prompts re-registered every unchanged prompt template, because it compared a version id with a version object; and the startup banner crashed on a transport other than HTTP, SSE or stdio.
- Fixes from a full review of the unreleased changes:
  - `datarobot-genai-mcp[drmcp]` (and `[drmcp-builtin]`) also installs `opentelemetry-instrumentation-logging`, where the OpenTelemetry logging handler lives since `opentelemetry-sdk` 1.46. A fresh install that resolves the newest versions (`uvx ... datarobot-mcp`, a git install) no longer stops at start with `cannot import name 'LoggingHandler'`; a project on its lock was not affected.
  - `start_server.sh` no longer builds the project at start (`uv sync --no-install-project`), so a deploy on the pinned execution environment starts without reaching the package index when its lock matches the environment. It also keeps the image's `PYTHONPATH`, which the FIPS images use to load their crypto guard.
  - `datarobot-genai-mcp`: the `experimental.dynamic_prompts` capability is advertised to clients on the newest MCP protocol too; tools proxied from a user's own MCP server keep the category name `PROXIED_USER_MCP`; a tool that registers or removes a prompt no longer fails; the Google Drive tool's description no longer changes from one start to the next; telemetry still exports to a collector of your own (`OTEL_EXPORTER_OTLP_ENDPOINT`) when there is no DataRobot key.
  - Every route answers with or without the `URL_PREFIX`. On a DataRobot workload the platform sets the prefix and then forwards requests, and the readiness probe, without it: a probed workload never became ready, and its `/mcp` answered 404. A custom model, which receives requests with the prefix, is served as before.
  - The custom-model bundle no longer drops app files whose names only contain `env` or `tests` (`app/environment.py`, `app/tools/env_tools.py`, `app/contests/`): each exclude rule now names a whole file or folder.
  - `app/main.py` no longer uses the asyncio event-loop policy, which Python 3.14 deprecates and 3.16 removes; `server.run(loop_exception_handler=...)` sets its handler on the loop the server serves on. A server on Python 3.14 or 3.15 no longer prints two deprecation warnings at start.
  - The README and the architecture doc no longer list five `AWS_*` settings that no code reads.
  - A probed workload gets five minutes to start (a startup probe); the readiness probe alone gave it 30 seconds.
  - An image built from `dr_mcp/Dockerfile` compiles its Python files at build, so a container compiles nothing at start.
  - `MCP_WORKLOAD_READINESS_PATH` works as `.env.template` describes: an image built from this template is probed on `/`, a prebuilt image (`MCP_WORKLOAD_IMAGE_URI`) only on the path you set, and `none` turns the probe off.
  - The FIPS images set `UV_NO_BINARY_PACKAGE=cryptography`, so no wheel of it, with its own non-FIPS OpenSSL, is ever installed. A custom model deployment always runs on the `cryptography` the image built from source: `start_server.sh` leaves it in place whatever version the deploy's lock asks for (`uv sync --inexact --no-install-package cryptography`), so a release can move `cryptography` before the execution environment follows. On the Workload API with a platform execution environment, the platform's build step syncs the lock itself and still fails when the lock asks for another version. A package named in that variable that the image does not hold (`grpcio` on the "[DataRobot] Python 3 MCP" environment) still stops the start, with a message that says so.
  - The interactive and e2e test clients use the MCP SDK's timeouts (30 s, 300 s for reads) instead of 5 s. The documented custom-tool import is `from fastmcp.tools import ToolResult`.
- README: the runtime parameters sample named a list the deploy code does not read (`MCP_RECIPE_RUNTIME_PARAMETERS`); it now shows `MCP_USER_RUNTIME_PARAMETERS` and `MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS`.
- `task copyright-check` and `task copyright` in `dr_mcp` skip the MCP server code (`mcp_core`) and the FIPS guard (`fips`). In a fresh project the check failed on ten of their files, and the fix would have written headers into code the project does not own.
- README, `AGENTS.md` and the upgrade guide name the MCP component's version (0.0.89) beside the template's (11.14). The README's update section names the two changes that are easy to miss: deployment tools act as the caller, and the `X-DataRobot-Authorization-Context` header is no longer read.

## 11.14.0
- Updated `af-component-datarobot-mcp` template component from 0.0.70 to 0.0.89:
  - Updated datarobot-genai to 0.31.5: the MCP server starts when DataRobot rejects its API key, and tool calls run with the caller's external token.
  - Added a readiness probe to the MCP server workload, so a replacement waits until the new server is ready.
  - Documented when an agent can read the XAA settings from the server.
  - Defaulted the MCP server to the Python 3 MCP environment.
  - Updated dependencies to address CVE vulnerabilities across multiple packages including aiohttp, cryptography, langchain components, mcp, opentelemetry-api, filelock, pypdf, virtualenv, certifi, authlib, dnspython, and joserfc.
  - Enabled full CVE-sync and dependabot integration with automerge capabilities.
  - Fixed server staying down for a minute after a crash.
  - Removed workload preview deployment.
  - Added `_agent_runtime_parameters` to support MCP_WORKLOAD_ID.
- Updated `base` component from dcc1ce0 to 96fd8232b19a2d94b5c797b9eb6184957fea6d40:
  - Bumped pulumi library version.

## 11.13.0
- Updated `base` component from 1d8a24d to dcc1ce08c924fa00b4b0b3ad9022e190b4242fec:
  - Synced the pulumi-datarobot plugin version with the SDK floor and updated default pulumi-datarobot plugin version in taskfile.
  - Bumped pulumi library version.
- Updated `af-component-datarobot-mcp` template component from 0.0.62 to 0.0.70:
  - Refactored user runtime parameters and fixed workload environment propagation.
  - Replaced MCP_DEPLOYMENT_TYPE with user-driven boolean flag.
  - Bumped default MCP execution environment version ID.
  - Updated drmcp dependency and added uv lock generator pipeline.
  - Added MCP workload API integration.
  - Added MCP-Okta support documentation.
  - Made enclave entitlement test fixture mypy-clean and added type-checking infrastructure in CI.
  - Fixed workload use case linking bug.

## 11.11.0
- Upgraded MCP library `datarobot-genai[drmcp]` to `>=0.26.0,<0.27.0` (see [datarobot-genai CHANGELOG](https://github.com/datarobot-oss/datarobot-genai/blob/main/CHANGELOG.md) for full release notes). MCP-relevant changes since **0.23.18**:
  - **0.26.1** — `drmcputils/files`: shared-container, path-based `BlobStore` (single Files container discovered by a marker tag, prefix-based upload/listing) replacing the previous per-blob-container design. `drmcputils/panels`: conversation-scoped `PanelStore`, resolved per request from the `x-datarobot-conversation-id` header, so `list_panels` / `panels://{source}` return only the current conversation's panels instead of every panel across all conversations. `drtools/panels`: new `move_panel` tool to promote a panel between sources (e.g. staging→main) while preserving its id.
  - **0.25.4** — `drtools/vdb`: `vdb_query` validates that the deployment is a vector database before calling the prediction server.
  - **0.25.1** — `drtools/vdb`: `vdb_get` returns a clean not-found error for malformed vector-database IDs and uses `allow_redirects=False` so unexpected responses surface as structured errors; `vdb_deploy` submits and polls instead of blocking on the SDK's long async wait.
  - **0.23.25** — `drtools/vdb`: added `vdb_create`, `vdb_deploy`, and `vdb_get`; fixed `vdb_query`'s scoring route and a `vdb_list` 400 caused by an unsupported query param.
  - **0.23.19** — `drtools/files_api`: tweaked `description` / `description_ui` fields on file-related tools for clearer agent and user-facing text.
- Updated `af-component-datarobot-mcp` template component from 0.0.47 to 0.0.49 and bumped the default MCP execution environment version ID.

## 11.10.0
- Upgraded MCP library `datarobot-genai[drmcp]` to `>=0.23.18,<0.24.0` (see [datarobot-genai CHANGELOG](https://github.com/datarobot-oss/datarobot-genai/blob/main/CHANGELOG.md) for full release notes). MCP-relevant changes since **0.15.45**:
  - **0.23.18** — Replaced `datarobot-early-access` with stable `datarobot[fs]>=3.17`.
  - **0.23.15** — Fixed `workload_logs_get` (`list_workload_logs`) raising on every call due to wrong request `params` type.
  - **0.23.13** — New `mcp_client_with_xaa_support` MCP client type with XAA support in the NAT plugin.
  - **0.23.11** — `file_manage` delete rejects non-empty directories without `recursive=True`; `files_to_omit` on clone tolerates JSON-encoded strings.
  - **0.23.10** — Targeted log secret redaction (JWTs, Bearer/Basic, API keys); shared `log_redaction` patterns in `drmcputils`.
  - **0.23.9** — Agentic Resource Discovery (ARD) support; Global MCP tool registration uses a single source of truth.
  - **0.23.5** — Sandbox SLO/SLI metrics and OTel `MeterProvider` bootstrap; fixed OTEL endpoint/headers resolving as a pair when `otel_entity_id` is set.
  - **0.23.3** — Per-request category gates via `x-datarobot-mcp-enable-proxy` and `x-datarobot-mcp-enable-dynamic-tools` (default enabled; explicit `false` disables proxied user MCP or dynamic deployment tools for that request).
  - **0.23.2** — `file_manage` copy/move `overwrite` parameter; reject recursive `file_list` at `dr://`.
  - **0.23.1** — Renamed workload MCP tools (update allowlists); polished tool metadata across connectors, predictive, panels, files API, workloads, and web search.
  - **0.23.0** — *Breaking*: `dr_mem0_memory` TTL is now in days (`default_ttl_days` / `AGENT_MEMORY_TTL_DAYS`, was seconds).
  - **0.19.7** — Pre-defined MCP tool category filters and improved tool registration.
  - **0.19.4** — `x-datarobot-external-access-token` header support for Okta integration.
  - **0.18.14** — Panels served as read-only MCP resources (`panels://…`) with review tools; sandbox entitlement fix (`ENABLE_MCP_SANDBOX`); removed API-key enforcement on MCP startup (credentials from headers at runtime).
  - **0.18.8** — `MCPServerConfig` / `MCPToolConfig` extend `DataRobotAppFrameworkBaseSettings`.
  - **0.18.6–0.18.7** — Added `file_write`, `file_manage`, `file_import`, `file_get_status`, and `file_upload` Files API tools.
  - **0.18.2** — New Files API MCP tools (`file_list`, `file_info`, `file_read`, `file_sign`), gated by `ENABLE_FILES_API_TOOLS`.
  - **0.17.7** — Consolidated workload/artifact MCP tools (39→21) for agent ergonomics.
  - **0.17.4** — Workload lifecycle submit-and-poll pattern; `workload_wait_for_status` replaced by non-blocking `workload_get_status`.
  - **0.16.5–0.16.19** — Workload MCP tool suite: proton inspection, OTel logs, artifact management, builds/repos, and rolling replacement.
  - **0.15.127** — Workload settings and observability tools (`workload_settings_get`, `workload_stats`, `workload_events`, etc.).
  - **0.15.124** — Dynamic tools core moved to `drmcpbase` for shared use with global MCP.
  - **0.15.115** — `UserMCPProvider` for user MCP proxy.
  - **0.15.109** — `execute_code` sandbox via workload API; shared `is_tool_feature_enabled` tool-gating policy.
  - **0.15.108** — Atlassian (Jira/Confluence): `AtlassianAuth` supports OAuth Bearer (HTTP) and API token Basic auth (config) via `ATLASSIAN_API_TOKEN`, optional `ATLASSIAN_EMAIL` / `ATLASSIAN_SITE_URL`.
  - **0.15.107** — MCP catalog transforms moved to `drmcpbase.fastmcp_transforms`; optional `x-datarobot-mcp-tools` header filters `tools/list` and `tools/call` by exact tool name.
  - **0.15.106** — `AUTH_RESOLUTION_STRATEGY` (`http` or `config`, default `http`) on `ToolsAuthCredentials`; strategy-aware token/secret/OAuth resolution; FastMCP auth middleware refactored into injectable `drmcpbase` middleware wired by `drmcp`.
  - **0.15.103** — Tool credentials refactored to `ToolsAuthCredentials` / `DataRobotCredentials` on `DataRobotAppFrameworkBaseSettings` (env, runtime params, `.env`, file secrets, `pulumi_config.json`); replaced `MCPServerCredentials`; added third-party config fields for Tavily, Perplexity, and Atlassian.
  - **0.15.102** — Jira `Issue` model tolerates real payloads (optional assignee email, `displayName` / `accountId` fallbacks).
  - **0.15.101** — Removed OAuth provider startup gating (`IS_*_OAUTH_PROVIDER_CONFIGURED`); predictive tools default to disabled (opt in via `ENABLE_PREDICTIVE_TOOLS` / `MCP_CLI_CONFIGS`); `/metadata` reports tool `enabled` only.
  - **0.15.100** — Renamed MCP tools (unit, integration, and acceptance tests updated).
  - **0.15.93** — Per-user DataRobot API access: `request_user_dr_client` / `request_user_dr_sdk` (ContextVar-scoped); removed `get_sdk_client()` / `get_api_client()` from `drmcp.core.clients` (use `request_user_dr_sdk` from `drtools`).
  - **0.15.82** — Removed memory management MCP tools, S3-backed agent storage, and `enable_memory_management` / AWS S3 credential fields (dropped `boto3` from the `drmcp` extra).
  - **0.15.81** — `MCPServerConfig` reads `pulumi_config.json` and standard OTEL exporter env vars for local tracing.
  - **0.15.79** — New `drmcpbase` subpackage/extra; Jira/Confluence use separate OBO token resolvers and headers; dynamic prompt removal uses FastMCP 3.x APIs.
  - **0.15.76** — Pinned `starlette>=1.0.1` and hardened MCP middleware path handling (CVE-2026-48710).
  - **0.15.59** — Dynamic tools: chat-capable deployments route to `/chat/completions` instead of `/predictions`.
  - **0.15.49** — Predictive tool `is_eligible_for_timeseries_training`: richer cadence and data-quality signals, clearer errors (what / why / fix), duplicate-row detection, and scoring-dataset handling when the target is all-null.
  - **0.15.48** — New vector-database MCP tools: `list_vector_databases` and `query_vector_database`, implemented with `tool_metadata` and plain dict returns in drtools.
  - **0.15.45** — Predictive batch scoring as submit-and-poll: `predict_by_ai_catalog` / `predict_from_project_data` return job metadata early; new `get_batch_prediction_job_status`; `get_batch_prediction_results` with configurable download timeouts; `get_exploratory_insights` optional catalog-backed column profile and histogram; realtime predict tool docs updated for the batch flow.
- **Deployment infra aligned with library auth/config model:**
  - Removed Jinja2-based `metadata.yaml` / `model-metadata.yaml` generation at deploy time; deleted `dr_mcp/metadata.yaml` and `dr_mcp/user-metadata.yaml`.
  - Added `infra/infra/dr_mcp_api_keys.py` to register Perplexity, Tavily, and Atlassian credentials as DataRobot runtime credentials when `AUTH_RESOLUTION_STRATEGY=config` and the relevant tools are enabled.
  - `infra/infra/dr_mcp.py` passes `auth_resolution_strategy` as a runtime parameter; removed AWS S3 credential wiring, OAuth “configured” booleans, and `enable_memory_management`.
  - Infra: replaced `jinja2` with direct `pulumi-datarobot>=0.10.33` dependency; bumped `datarobot-pulumi-utils` to `>=0.1.6`; default Pulumi DataRobot plugin updated to v0.10.36; lineage managers export MCP metadata record counts to the Pulumi stack; updated unit tests.
- **DR CLI (`dr_mcp.yaml`):**
  - Added optional **Configure tool credentials via environment variables** (`config_auth`) under enabled tools; opens an `auth_config` section for Perplexity/Tavily API keys and Atlassian token auth.
  - Config mode is opt-in (default remains HTTP auth); guidance notes that OAuth 2 tools (Google Drive, Microsoft Graph) are not supported in config mode and that config credentials should only be used for personal, non-shared agents.
  - Updated default MCP execution environment version ID.
- **User config:** `user_config.py` and `user_credentials.py` now extend `DataRobotAppFrameworkBaseSettings` (env, runtime params, `.env`, and `pulumi_config.json`) instead of hand-rolled `BaseSettings`.
- **Local dev / tracing:**
  - Infra: new `start`, `deploy-dev`, `dev`, and `check-use-case-id` tasks; `dr-experimentation-plugin-check` ensures the `xp` plugin is installed.
  - `dr_mcp/Taskfile.yaml`: `dev` task backgrounds `dr xp` for the local experimentation tracing dashboard.
  - `.env.template`: optional `OTEL_SDK_DISABLED` note.
- **Docs:** MCP guides moved to [`docs/datarobot-mcp/`](docs/datarobot-mcp/README.md) (client setup, architecture, dynamic tools, custom tools, deployment info); removed `dr_mcp/dev.md`; README updated for user runtime parameters via `DataRobotAppFrameworkBaseSettings` in `user_config.py` instead of `user-metadata.yaml`; [`docs/base.md`](docs/base.md) adds local OTel tracing guidance.
- **Agent skills:** Added `.claude/skills` symlink and `datarobot-app-framework-setup` skill for official DataRobot agent skills.
- **Template sync:** Refreshed `.datarobot/answers/base.yml` and `.datarobot/answers/drmcp-dr_mcp.yml` from upstream `af-component-base` and `af-component-datarobot-mcp` components.
- **CI:** Bumped `actions/checkout` 6→7 and `arduino/setup-task` 2→3.

## 11.9.0
- Upgraded MCP library `datarobot-genai[drmcp]` (see [datarobot-genai CHANGELOG](https://github.com/datarobot-oss/datarobot-genai/blob/main/CHANGELOG.md) for full release notes). MCP-relevant changes since **0.15.32** (the version noted in 11.8.0):
  - **0.15.49** — Predictive tool `is_eligible_for_timeseries_training`: richer cadence and data-quality signals, clearer errors (what / why / fix), duplicate-row detection, and scoring-dataset handling when the target is all-null.
  - **0.15.48** — New vector-database MCP tools: `list_vector_databases` and `query_vector_database`, implemented with `tool_metadata` and plain dict returns in drtools.
  - **0.15.45** — Predictive batch scoring as submit-and-poll: `predict_by_ai_catalog` / `predict_from_project_data` return job metadata early; new `get_batch_prediction_job_status`; `get_batch_prediction_results` with configurable download timeouts; `get_exploratory_insights` optional catalog-backed column profile and histogram; realtime predict tool docs updated for the batch flow.

## 11.8.0
- Upgraded MCP `datarobot-genai` from 0.15.2 to 0.15.32
  - Improved predictive drtools for MCP agents: rich tool_metadata descriptions, robust batch download polling and async-safe waits, safer CSV/JSON parsing for realtime predict, and more resilient deployment CSV validation (importance + whitespace/empty rows).
  - Categorized ToolErrors, OAuth access tokens with x-datarobot-*-access-token fallback, MCP logging that surfaces kinds to FastMCP, SDK ClientError → tool errors in predictive tools and improved third party APIs tool_metadata descriptions.
  - Implemented pagination for predictive data MCP tools.
  - Improved MCP lineage sync logic and made it always run during user MCP startup.
  - Implemented pagination for predictive model MCP tool.

- **Recipe vs base scaffolding are separate now (#115, APP-5614).** Before, one upstream “base” package carried both generic app defaults and recipe-specific pieces. Now the template uses two upstream inputs: **base** (shared DataRobot app defaults) and **datarobot-recipe** (recipe-specific defaults). That split required updating how answers are wired in and a few follow-up corrections.
- **MCP / `dr_mcp` template brought up to date (#114, #116, #120).** The files that come from the community MCP component (`af-component-datarobot-mcp`), including the snapshot under `.datarobot/answers/drmcp-dr_mcp.yml`, were refreshed to match that repo. #120 also adds template files that were supposed to ship with an earlier refresh but were missing.
- **Default answer files refreshed (#113, #117, #118, #119).** The checked-in defaults under `.datarobot/answers/` (`base.yml`, `datarobot_recipe.yml`, and related bumps) were updated to the same versions as the current `af-component-base` (and matching recipe answer) sources, so a new copy of this template starts with those up-to-date defaults.

## 11.6.2
  - Infra: raise minimum `litellm` to `>=1.74.9` (addresses CVE-2025-45809 for proxy `/key/block`)
  - DR CLI (`dr_mcp.yaml`): set `MCP_CLI_CONFIGS` multiselect to `optional: true` so Enter works with no selections

## 11.6.1
  - Updated `dr_mcp` component from 0.0.13 to 0.0.15:
  - Fix loading JSON schemas from the package directory in DRUM adapter to work from wheel or source
  - Fix dynamic tool deployment registration to filter deployments with tool tag name and value using strict AND logic
  - Fix configuration parsing to correctly disable predictive tools when MCP_CLI_CONFIGS is empty
  - Added always_prompt option to the MCP CLI config
  
## 11.6.0
- Upgrade datarobot-genai[drmcp] to >=0.5.12,<0.6.0
- Constrain Python to >=3.11,<3.14
- Add dev tools lineage: CLI `load-and-save-mcp-item-metadata` to export MCP tools, prompts, and resources metadata to YAML
- Add Taskfile task `load-and-save-mcp-item-metadata` and unit tests for lineage (entities, utils, CLI)
- Improve port-in-use handling: check before start and show user-friendly message with `lsof`/`kill` hints when MCP server port is already in use
- Add DR CLI options: "Register DataRobot dynamic tools on startup" and "Register DataRobot dynamic prompts on startup" (dynamic_tools, dynamic_prompts)
- Infra: use `resolve_execution_environment_version` from datarobot_pulumi_utils for execution environment version resolution
- Add infra tests for dr_mcp Pulumi module
- Taskfile: emoji in task descriptions; simplify dev task; deploy task uses DeployComponents list
- Template updates from af-component-datarobot-mcp and base (answers/drmcp-dr_mcp.yml, answers/base.yml)
- Add click>=8.3.0 for dev (lineage CLI)

## 11.5.0
- Upgrade to latest gen ai drmcp to >=0.4.2
- Add DR CLI support
- Add new integration tools:
    - gdrive
    - microsoft_graph
    - jira
    - confluence
    - perplexity
    - tavily

## 11.4.0
- Upgrade gen ai drmcp to 0.1.71 version
- Upgrade core libraries
- Fix client auth token
- Add DR ascii banner
- Add prefix for DR Pulumi assets when deployed
- Fix task file
- Add prompt management support
- Add CLEAN_PYTHON_ENV for codespace env
- Update README.md

## 11.2.4
- Fix readme file bug
- Add session secret
- Expose deployment ID

## 11.2.3
- Upgrade to use datarobot-genai drmcp library
- Rename infra user configs to be based on the mcp template name

## 11.2.2
- Update documentation
- Add deployment support to old releases
- Implement header forwarding
- Pin fastmcp to 2.12.2

## 11.2.1
- Exclude unit test workflow from the public repo
- Update documentations

## 11.2.0
- Initial DataRobot MCP Template Implementation
- DataRobot Predictive Tools
- Dynamic DataRobot Tool Registration
- Bring Your Own Tools
- Tracing Support
