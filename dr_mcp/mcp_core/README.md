# datarobot-genai-mcp

The code behind DataRobot MCP servers: `drmcp`, `drmcpbase`, `drmcputils` and `drtools`, in the Python package `datarobot_genai_mcp`. These packages used to ship in `datarobot-genai`. They now live here, as source in the DataRobot MCP template.

## Use it

**In the template**, there is nothing to install. The app, one folder up, imports this folder: `uv sync` there puts it on the import path on your machine, and a deployment carries the folder and puts `mcp_core/src` on the Python path. See "The MCP server code" in the template's README.

**Outside the template**, install it from a release tag of the public template (replace `<tag>` with the release, for example `11.15.0`). The package isn't on PyPI, so this needs `git`:

```bash
uv add "datarobot-genai-mcp[drmcp] @ git+https://github.com/datarobot-community/datarobot-mcp-template@<tag>#subdirectory=dr_mcp/mcp_core"
```

### Extras

| Extra | What it adds |
|---|---|
| `[drmcp]` | The MCP server framework for your own tools, with no tool library |
| `[drmcp-builtin]` | `[drmcp]` plus DataRobot's own tools; what `datarobot-mcp` runs |
| `[drtools-datarobot]` | The tool families that call DataRobot (predictive, workloads, files, vector databases, Use Cases, docs) |
| `[drtools-websearch]` | The web search tool families (Tavily, Perplexity) |
| `[drtools-connectors]` | The tool families that call third-party services: `[drtools-websearch]` plus Jira, Confluence, Google Drive and Microsoft Graph |
| `[drtools]` | Every tool family |
| `[drmcpbase]` | The framework the shared packages build on (FastMCP), without the template's server; `[drmcp]` includes it |

### Moving from datarobot-genai

For the names the template documents (everything under `datarobot_genai_mcp.drmcp`), the import paths are the same apart from the first part, and the extras keep their names:

| datarobot-genai | datarobot-genai-mcp |
|---|---|
| `datarobot-genai[drmcp]` | `datarobot-genai-mcp[drmcp]` |
| `from datarobot_genai.drmcp import …` | `from datarobot_genai_mcp.drmcp import …` |
| `from datarobot_genai.drtools.jira import …` | `from datarobot_genai_mcp.drtools.jira import …` |

A few internal modules are not where `datarobot-genai` had them, because each now lives with the server that runs it:

| In datarobot-genai | Now |
|---|---|
| `drmcpbase.oauth_protected_resource_metadata` | `drmcp.core.oauth_protected_resource_metadata` |
| `drmcpbase.auth.jwt`, the JWT errors of `drmcpbase.auth.exceptions` | `drmcp.core.auth` |
| `drmcpbase.tool_metrics`, `drmcpbase.datarobot_otel_metrics` | `drmcp.core` |
| `drmcpbase.mcp_providers`, `drmcpbase.feature_flags`, `drmcpbase.auth.enums` and the bearer-header errors | Not in this package: they are part of DataRobot's hosted MCP server |

Both packages can be installed side by side without clashing.

Behaviour that differs from `datarobot-genai`:

- There is no authorization-context injection (`x-datarobot-authorization-context`). A connector tool takes the caller's provider token from the `x-datarobot-<provider>-access-token` header; the template's server has no other source. A server that installs a token broker (`install_token_broker`) and sets the user each request acts for (`set_current_principal`) asks the broker first, and falls back to the header when the broker cannot mint a token. The header segments are `jira`, `confluence`, `google-drive` and `microsoft-graph`; an agent that relied on the context sends these itself.
- A deployment tool's `deployment_id` is in the tool's `_meta`, not its annotations.
- It runs on FastMCP 4 and the MCP Python SDK 2.x.

## Who runs which part

| Package | Who runs it |
|---|---|
| `drmcp` | The template's server: `create_mcp_server`, its settings, start-up, OAuth metadata, metrics and the `datarobot-mcp` command |
| `drmcpbase`, `drmcputils`, `drtools` | Every DataRobot MCP server, the template's and DataRobot's hosted one: the tools, and the framework pieces both build on |

The shared packages never import `drmcp`; the template's tests check it.

## Extend it, then change it

A project adds to the server from its own `app/` folder first: tools, prompts, resources, HTTP routes and middleware all have an extension point, importable from `datarobot_genai_mcp.drmcp`. They are listed in the template's `docs/datarobot-mcp/extending_the_server.md`, and the template's tests keep each one working. Modules below `datarobot_genai_mcp.drmcp` are internal and can be reorganized in any release.

When no extension point fits, edit the files under `src/`. In the template, a local run uses the change at once, and a deployment carries it. If you change this code, you maintain your changes: a later template update merges with them, and conflicts where both changed the same lines.

## Develop

This folder has no lock file or tool environment of its own. Its linters run in the app's environment, one folder up, on the versions the app ships:

```bash
# from the app folder
uv sync --all-extras
task lint-core     # ruff and mypy with this folder's settings

# or from this folder
uv build           # builds the package the way it is published
```

The template's own tests of this code stay in the template's development repository; projects made from the template do not carry them.
