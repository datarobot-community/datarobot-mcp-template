# Upgrading an older project

This page is for a project made from template 11.14 or older, or from MCP component 0.0.89 or older. Those ran on the `datarobot-genai` library. This version runs on the code in `dr_mcp/mcp_core`, on FastMCP 4 and the MCP SDK 2, so an existing project needs a few changes when it takes it.

## Take the update

A project that holds the MCP component takes it with one command, run in the project's root:

```bash
dr component update .datarobot/answers/drmcp-dr_mcp.yml
```

A project that is a copy of the template repository takes these files together; they only work as a set: `dr_mcp/mcp_core/`, `dr_mcp/fips/`, `dr_mcp/pyproject.toml`, `dr_mcp/uv.lock`, `dr_mcp/start_server.sh`, `dr_mcp/Dockerfile`, `dr_mcp/.dockerignore` and `infra/`.

The update merges the template's changes with yours. It conflicts only in a file that both changed, and only where the same lines changed. In a test, a project with a tool, a setting, a `create_mcp_server` argument and a package of its own had two conflicts, both from the package: `dr_mcp/pyproject.toml` and `dr_mcp/uv.lock`.

### Settle a conflict in `pyproject.toml` and `uv.lock`

In `dr_mcp`:

```bash
git checkout --theirs uv.lock   # take the template's lock
# In pyproject.toml, keep the template's lines and add your own packages back. Then:
uv lock                         # adds your packages to the lock
```

## After the update

1. Use Python 3.11.5 or newer, then run `task install`. Packages of your own must work with FastMCP 4 and the MCP SDK 2.
2. Change these imports in your own files under `dr_mcp/app/` and in your tests. A tool, prompt or resource file that still has an old one stops the server at start, with the line to change. Any other file of yours there that cannot be imported now stops the start too, naming the file and the missing module or name; it used to be skipped with a warning, and the server started without its tools. This version no longer brings some modules the old one did, such as `more_itertools`, `keyring`, `httpx_sse` and `importlib_metadata`: add the package to your own dependencies if a file of yours imports one.

   | Before | Now |
   |---|---|
   | `from datarobot_genai.drmcp import ...` (also `drtools`, `drmcputils`) | `from datarobot_genai_mcp.drmcp import ...` |
   | `from fastmcp.tools.tool import ToolResult` | `from fastmcp.tools import ToolResult` |
   | `from fastmcp.prompts.prompt import ...` | `from fastmcp.prompts import ...` |
   | `from fastmcp.resources.resource import ...` | `from fastmcp.resources import ...` |
   | `from mcp.server.fastmcp import FastMCP` | `from fastmcp import FastMCP` |

3. Use the MCP SDK 2 names in your tests and clients: `is_error`, `structured_content`, `input_schema`, `requested_schema` (were `isError`, `structuredContent`, `inputSchema`, `requestedSchema`). `streamablehttp_client(url=..., headers=...)` is now `streamable_http_client(url, http_client=...)` and yields two streams, not three; `dr_mcp/test_interactive.py` shows it.
4. If a client read a deployment tool's `deployment_id` from the tool's annotations, read it from the tool's `_meta`.
5. The server no longer reads the `X-DataRobot-Authorization-Context` header. The Jira, Confluence, Google Drive and Microsoft Graph tools take the user's token only from `x-datarobot-<provider>-access-token` (`jira`, `confluence`, `google-drive`, `microsoft-graph`). A client that sends only the authorization context gets no token for these tools until it sends that header, and DataRobot agents built on `datarobot-genai` send only the authorization context today. These four tool families are off by default.
6. Deployment tools now act as the caller. When a call carries a credential of its own (a DataRobot API key or an identity provider token), the tool calls the deployment with it, in place of the key the deployment was registered with. So each caller needs their own access to the deployment: share it with the users, or the agent key, that call it. Only a call with no credential uses the registered key.
7. If your `.env` sets `DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID` to an older version of the Python 3 MCP environment, clear it. With an old version the server installs most of its packages from a package index at every start.
8. On a pinned execution environment the server now stops when it cannot install what its `uv.lock` asks for; it used to start on whatever the environment held. Keep the lock the template ships, or make sure the cluster reaches a package index.
9. An image built from `dr_mcp/Dockerfile` is now Python 3.15 with FIPS 140-3 enforced: your own packages need Python 3.15 wheels or must build in the image, and `hashlib.md5()` for security use fails. The `BASE_IMAGE` build argument selects another base.
10. If you deploy a prebuilt image (`MCP_WORKLOAD_IMAGE_URI`), set `MCP_WORKLOAD_READINESS_PATH=/` to keep its readiness probe.
11. The version in the start banner and in `/metadata` (`drmcp_genai_version`) is now the version of the MCP server code in `dr_mcp/mcp_core`, not of `datarobot-genai`.
12. `SESSION_SECRET_KEY` is no longer needed: leave it or remove it. Run the `dr` CLI setup again if you want to be offered the five new tool families.

## A project that stays on the old version

A project that stays on template 11.14 or older, or on MCP component 0.0.89 or older, needs a version of the "[DataRobot] Python 3 MCP" execution environment built before November 2026. Newer versions run a Python those projects do not accept, and from this release they hold no `datarobot_genai` library, so an older project cannot start on them. Pin a version in the project's `.env` with `DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID`. The README lists the versions to use, under "A project that stays on the old version".
