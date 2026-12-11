# MCP server: instructions for coding agents

`dr_mcp/` is an MCP server built on FastMCP. It runs as its own service: agents and MCP clients reach it over HTTP, never through a Python import.

## What is in this folder

| Path | What it is | Who changes it |
|---|---|---|
| `dr_mcp/app/` | The project's own code: tools, prompts, resources, routes, settings | You |
| `dr_mcp/mcp_core/` | The MCP server's code, as source (the Python package `datarobot_genai_mcp`). It is never installed: every run imports it from this folder | The template. Do NOT edit it unless the user asks |
| `dr_mcp/pyproject.toml`, `dr_mcp/uv.lock` | The packages the server needs | You, for your own packages |
| `dr_mcp/start_server.sh`, `dr_mcp/Dockerfile`, `dr_mcp/fips/` | How a deployment starts the server and builds its image | The template |
| `infra/` | The Pulumi code that deploys the server; see `infra/AGENTS.md` | The template, except `infra/infra/dr_mcp_user_params.py` |

## Rules

- Work inside `dr_mcp/` only. Do NOT import code from outside it: the server has its own dependencies.
- Put the project's code in `dr_mcp/app/`. A template update never touches a file added there, so it cannot conflict with one.
- Do NOT edit `dr_mcp/mcp_core/` to add behavior. Use an extension point (see "Extend the server, do not change it"). If none fits, stop and tell the user: an edit there is theirs to maintain across template updates.
- Import the server's names from `datarobot_genai_mcp.drmcp` only. Modules below it (`datarobot_genai_mcp.drmcp.core...`) are internal and can change in any release. Never import `datarobot_genai`: this server does not have it.
- NEVER hardcode an API key or a secret, and never log a token or a request header's value. Read settings from `app/core/user_config.py`.
- Keep `dr_mcp/uv.lock` in step with `dr_mcp/pyproject.toml`: run `uv lock` in `dr_mcp/` after you change a dependency. A deployment installs exactly what the lock says.

## Extend the server, do not change it

`dr_mcp/mcp_core/` belongs to the template, and a template update brings a new version of it. So a project adds to the server from its own files:

1. Put the new code in `dr_mcp/app/`: a tool, prompt, resource or route in its folder, anything else through `app/main.py` or `app/core/server_lifecycle.py`. The table under "What you can add" says which.
2. Import only from `datarobot_genai_mcp.drmcp`.
3. If no extension point fits, do not edit `mcp_core` on your own. Tell the user what is missing and that an edit there has to be merged at every template update, and let them choose. If they choose the edit, change as few lines as you can and add a test for it under `dr_mcp/app/tests/`.

Read `mcp_core` freely: it is the reference for how the server behaves. When the task is a contribution to the template itself, the template's `CONTRIBUTING.md` has the rules for changing it.

## Commands

Install before any change, and run the linters and tests after every change:

```shell
dr task run dr_mcp:install     # install dependencies
dr task run dr_mcp:dev         # run the server locally: http://localhost:8080/mcp/
dr task run dr_mcp:lint        # format, lint and type-check app/
dr task run dr_mcp:test        # run the unit tests
```

`dr task run dr_mcp:lint-core` checks `mcp_core/`. Run it after a template update, or after an edit there that the user asked for. The template's own tests of `mcp_core/` are not copied into projects made from it: cover an edit there with a test under `app/tests/`.

## Add a tool

Create `dr_mcp/app/tools/<domain>_tools.py`. Every module in that folder is imported at start, so a decorated function needs no registration. A module that cannot be imported stops the start, with a message that names the file and the missing module or name.

```python
from typing import Annotated

from datarobot_genai_mcp.drmcp import dr_mcp_tool
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult


@dr_mcp_tool(tags={"billing", "read"})
async def invoice_total(
    invoice_id: Annotated[str, "The invoice to total, e.g. INV-7."],
) -> ToolResult:
    """Return the total of one invoice."""
    if not invoice_id.strip():
        raise ToolError("invoice_id cannot be empty.")
    return ToolResult(structured_content={"invoice_id": invoice_id, "total": 42})
```

- A tool MUST be `async def` and return `ToolResult`.
- The docstring and each `Annotated[...]` description are what the model reads to choose and call the tool. Make them specific.
- Raise `ToolError` for a bad argument or an expected failure.
- Give every tool tags. Scopes can be attached to a tag (see "Authentication").
- Say what the tool does to its data: `annotations={"readOnlyHint": True, "destructiveHint": False}` for a tool that only reads, both `False` for one that only adds something new, and `readOnlyHint` `False` with `destructiveHint` `True` for one that can change or remove something that exists. A client decides from these when to ask the user first.
- Add a test in `dr_mcp/app/tests/` for every tool.

To call DataRobot as the person who called the tool, not as the server:

```python
from datarobot_genai_mcp.drmcp import request_user_dr_sdk

with request_user_dr_sdk() as dr:
    deployments = dr.Deployment.list()
```

It takes the caller's DataRobot token from the request, and raises `ToolError` when the request has none.

## What you can add

Each of these is used from `dr_mcp/app/`. Examples for all of them are in `docs/datarobot-mcp/extending_the_server.md`.

| To add | Use | Where |
|---|---|---|
| A prompt | `@dr_mcp_prompt` with `PromptInitArguments` | A module in `app/prompts/` |
| A resource | `@dr_mcp_resource` with `ResourceInitArguments` | A module in `app/resources/` |
| An HTTP route | `@dr_mcp_route("/path", methods=[...])` | A module in `app/routes/` |
| HTTP middleware | `create_mcp_server(http_middleware=[...])` | `app/main.py` |
| MCP middleware (tool calls, listings) | `mcp.add_middleware(...)` in `pre_server_start` | `app/core/server_lifecycle.py` |
| Instructions for clients | `mcp.instructions = "..."` in `pre_server_start` | `app/core/server_lifecycle.py` |
| Steps at start and stop | `pre_server_start`, `post_server_start`, `pre_server_shutdown` | `app/core/server_lifecycle.py` |
| A setting | A field on `UserAppConfig` | `app/core/user_config.py` |
| A credential | A field on `UserAppCredentials` | `app/core/user_credentials.py` |
| Web server settings | `server.run(uvicorn_config={...})` | `app/main.py` |

- Write a route's path without a URL prefix, and register it with `dr_mcp_route`, never with FastMCP's `custom_route`: on DataRobot the server is mounted under a prefix, and only `dr_mcp_route` applies it. A route on a path and method the server already serves (`/`, `/metadata`) stops the start with a message that names it.
- `uvicorn_config` cannot set `host`, `port` or `log_level`: those come from `MCP_SERVER_HOST`, `MCP_SERVER_PORT` and `MCP_SERVER_LOG_LEVEL`.
- Your HTTP middleware runs after the server has settled the request path and before it checks the caller's token.

## Settings and secrets

- A setting is a field on `UserAppConfig`. The field `billing_api_url` reads the environment variable `BILLING_API_URL`, locally from `.env`.
- On a deployment, a setting arrives as a runtime parameter. Add an `MCPRuntimeParameter` with the field's name to `MCP_USER_RUNTIME_PARAMETERS` in `infra/infra/dr_mcp_user_params.py`, or the deployed server does not see it. A secret goes in `MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS` in the same file.
- Never commit `.env`.

## Deployments and prompts from DataRobot

The server can serve things that live in DataRobot, with no code in `app/`:

- **Deployments as tools.** A deployment tagged `tool` (tag name and tag value) becomes a tool. `MCP_SERVER_REGISTER_DYNAMIC_TOOLS_ON_STARTUP=true` registers them at start; the `/registeredDeployments` routes list, add and remove them while the server runs. See `docs/datarobot-mcp/dynamic_tool_registration.md`.
- **Prompts.** `MCP_SERVER_REGISTER_DYNAMIC_PROMPTS_ON_STARTUP=true` registers the prompts in DataRobot's prompt management as MCP prompts; the `/registeredPrompts` routes list, add and remove them while the server runs.

Both need `DATAROBOT_API_TOKEN` and `DATAROBOT_ENDPOINT`. Without them the server still starts, with the tools and prompts from `app/` only.

## Authentication

Know who checks what before you change anything here:

- **The DataRobot gateway authenticates every request** to a deployed server, from the `Authorization: Bearer <DataRobot API token>` header, before the request reaches this code. The server does not validate that token. Do NOT add your own check of it in a tool.
- **OAuth is opt-in.** With no OAuth setting, nothing below is active.

### Scopes on tools

Declare the OAuth scopes a tool needs in one of two ways:

```python
from datarobot_genai_mcp.drmcp import dr_mcp_tool, require_scopes


@dr_mcp_tool(tags={"billing", "write"}, auth=require_scopes("mcp:tools:write"))
async def cancel_invoice(...) -> ToolResult: ...
```

or by tag, with no code change: `MCP_OAUTH_TAG_SCOPES_WRITE=mcp:tools:write` applies to every tool tagged `write`.

- Every listed scope is required, not any one of them.
- `MCP_OAUTH_SCOPE_SOURCE` chooses which declarations count: `both` (default), `code` or `tags`.
- Declared scopes are published in `scopes_supported` on their own. Nothing keeps them in sync by hand.
- **A declared scope is enforced only when `MCP_ENABLE_OAUTH_CLAIM_VALIDATION=true`.** Without it a scope is published and never checked. Do not tell the user a tool is protected by a scope unless that setting is on.
- Declare a scope on every tool that changes or deletes something.

### Cross-Application Access (XAA)

XAA lets an agent read how to get a token for this server from the server itself, at `/.well-known/oauth-protected-resource` (RFC 9728), and then call it with that token.

| Setting | What it does |
|---|---|
| `MCP_XAA_TRUSTED_ISSUER`, `MCP_XAA_EXCHANGE_AUDIENCE`, `MCP_XAA_TOKEN_URL`, `MCP_XAA_SCOPES` | Publish the `cross_application_access` block. All four or none: a deploy with only some of them fails |
| `MCP_XAA_TOKEN_AUDIENCE` | The audience this server expects on the token. Unset means the audience is not checked, so set it in production |
| `MCP_XAA_TOKEN_ENDPOINT_AUTH_METHOD` | `private_key_jwt` is the only method |
| `MCP_OAUTH_RESOURCE`, `MCP_OAUTH_AUTHORIZATION_SERVERS` | The `resource` and `authorization_servers` fields of the published metadata |
| `MCP_ENABLE_UNAUTHENTICATED_WELL_KNOWN_ROUTE` | Serve the metadata without a token. An agent reads it before it has one, so XAA discovery needs `true`, and the cluster must also allow anonymous access to that path |
| `MCP_ENABLE_OAUTH_CLAIM_VALIDATION` | Check the XAA token on every request, and enforce tool scopes |

With claim validation on, each request must carry the XAA token in the `x-datarobot-external-access-token` header:

| Request | Answer |
|---|---|
| No token, or one that is not a JWT | `401 invalid_token` |
| The `aud` claim is missing or is not exactly `MCP_XAA_TOKEN_AUDIENCE` | `403 invalid_token` |
| A tool call without a scope the tool requires | `403 insufficient_scope` |

The health route and everything under `/.well-known/` are never checked. Your own routes are checked like the server's.

The server does not verify the XAA token's signature: the DataRobot gateway does, and fills that header. So a server reachable without the gateway accepts forged claims. Never suggest exposing it directly.

Set these in `.env`; the deploy passes them to the server. The full walkthrough is `docs/datarobot-mcp/oauth_authentication.md`.

## How it is deployed

- `ENABLE_MCP_ON_WORKLOAD_API` chooses the mode: unset or `false` deploys a custom model (serverless); `true` deploys a workload.
- Every deployment starts through `dr_mcp/start_server.sh`. Do not replace it with a direct `python` command: it puts `mcp_core/src` on the Python path and installs what `uv.lock` asks for.
- The MCP endpoint is `/mcp` under the deployment's URL: `https://<datarobot>/api/v2/deployments/<id>/directAccess/mcp/` for a custom model, the workload's endpoint plus `/mcp` for a workload.
- Deploy commands and their troubleshooting are in `infra/AGENTS.md`.
- The setting the deploy reads to reuse an existing execution environment is `DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT` (see `.env.template`); the `DATAROBOT_DEFAULT_EXECUTION_ENVIRONMENT` that `infra/AGENTS.md` names is read by nothing.

## Tests

- Unit tests go in `dr_mcp/app/tests/unit/`, integration tests in `dr_mcp/app/tests/integration/`.
- An integration test talks to the server through a real MCP session:

```python
from datarobot_genai_mcp.drmcp import integration_test_mcp_session


async def test_invoice_total() -> None:
    async with integration_test_mcp_session() as session:
        result = await session.call_tool("invoice_total", {"invoice_id": "INV-7"})
        assert not result.is_error
```

## Template updates

`dr component update .datarobot/answers/drmcp-dr_mcp.yml` brings in a newer template. It merges the template's changes with the project's, and can only conflict in a file both changed. After an update, run `dr task run dr_mcp:test` and `dr task run dr_mcp:lint-core`. A project made from template 11.14 or older, or from MCP component 0.0.89 or older, needs the changes in `docs/datarobot-mcp/upgrading.md`.

## Read more

`docs/datarobot-mcp/` holds a guide for each topic: `custom_tools.md`, `extending_the_server.md`, `oauth_authentication.md`, `dynamic_tool_registration.md`, `mcp_server_architecture.md` (every setting) and `mcp_client_setup.md`.
