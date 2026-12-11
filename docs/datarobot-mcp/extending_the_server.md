# Extending the server

The MCP server's code is in `dr_mcp/mcp_core`, as source, and you can read and change all of it. Most changes don't need that. The server has extension points that you use from your own files in `dr_mcp/app/`.

Use them first. A template update replaces or merges the files under `dr_mcp/mcp_core`, and never touches a file you added under `dr_mcp/app/`, so a file you add there cannot conflict with an update. The files the template itself ships in `app/`, such as `main.py`, are merged like any other: an edit of yours there conflicts only where the template changed the same lines.

## What you can add from `app/`

| To add | Use | Where it goes |
|---|---|---|
| A tool | `@dr_mcp_tool` | A module in `app/tools/` |
| A prompt | `@dr_mcp_prompt` | A module in `app/prompts/` |
| A resource | `@dr_mcp_resource` | A module in `app/resources/` |
| An HTTP route | `@dr_mcp_route` | A module in `app/routes/` |
| HTTP middleware | `create_mcp_server(http_middleware=[...])` | `app/main.py` |
| MCP middleware (tool calls, listings) | `mcp.add_middleware(...)` | `pre_server_start` in `app/core/server_lifecycle.py` |
| Instructions for clients | `mcp.instructions = "..."` | `pre_server_start` in `app/core/server_lifecycle.py` |
| Steps at start and stop | The `ServerLifecycle` class | `app/core/server_lifecycle.py` |
| Settings | The `UserAppConfig` class | `app/core/user_config.py` |
| Credentials | The `UserAppCredentials` class | `app/core/user_credentials.py` |
| Web server settings | `server.run(uvicorn_config={...})` | `app/main.py` |
| OAuth scopes on a tool | `require_scopes(...)` | The tool's decorator; see [OAuth resource-server authentication](oauth_authentication.md) |

Every module in `app/tools/`, `app/prompts/`, `app/resources/` and `app/routes/` is imported when the server starts, so a decorated function needs no registration.

Import every name from `datarobot_genai_mcp.drmcp`. The modules below it, such as `datarobot_genai_mcp.drmcp.core`, are internal: a release can reorganize them, and an import from one of them can then break.

## Prompts

```python
# dr_mcp/app/prompts/billing_prompts.py
from datarobot_genai_mcp.drmcp import PromptInitArguments, dr_mcp_prompt


@dr_mcp_prompt(prompt_init_args=PromptInitArguments(name="summarize_invoice", tags={"billing"}))
def summarize_invoice(invoice_id: str) -> str:
    """Ask for a short summary of one invoice."""
    return f"Summarize invoice {invoice_id} in three bullet points."
```

`PromptInitArguments` takes `name`, `title`, `description`, `icons`, `tags`, `enabled` and `meta`. Without a `name`, the function's name is used.

## Resources

```python
# dr_mcp/app/resources/billing_resources.py
from datarobot_genai_mcp.drmcp import ResourceInitArguments, dr_mcp_resource


@dr_mcp_resource(ResourceInitArguments(uri="billing://limits", mime_type="application/json"))
def billing_limits() -> dict[str, int]:
    """The spending limits the billing tools apply."""
    return {"per_invoice": 10_000}
```

`ResourceInitArguments` needs a `uri`. It also takes `name`, `title`, `description`, `icons`, `mime_type`, `tags`, `enabled`, `annotations` and `meta`.

## HTTP routes

A route is a Starlette handler: it takes a `Request` and returns a `Response`.

```python
# dr_mcp/app/routes/billing_routes.py
from datarobot_genai_mcp.drmcp import dr_mcp_route
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


@dr_mcp_route("/billing/status", methods=["GET"])
async def billing_status(request: Request) -> Response:
    return JSONResponse({"billing": "ok"})
```

Write the path without a URL prefix. On DataRobot the server is mounted under a prefix that differs between a custom model and a workload, and `dr_mcp_route` mounts your route where the server's own routes are. Don't call FastMCP's `custom_route` directly: a route registered that way has no prefix, and is not found on a deployment.

Your routes are behind the same checks as the server's own. The DataRobot gateway authenticates each request before it reaches the server. With `MCP_ENABLE_OAUTH_CLAIM_VALIDATION=true`, a request to your route also needs a valid token in `x-datarobot-external-access-token`. The server never checks that token on `/` or on a path under `/.well-known/`, so don't put a route of your own there unless anyone may read it.

A route of yours cannot take the place of one the server serves, such as `/` (the health check that DataRobot probes) or `/metadata`. The server refuses to start when a route of yours has the path and method of one of its own, or of another route of yours, and the message names the route. The same path with another method is a separate route.

## HTTP middleware

Pass Starlette middleware to `create_mcp_server` in `app/main.py`. The list is outermost first.

```python
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware

server = create_mcp_server(
    ...,
    http_middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=["https://app.example.com"],
            allow_methods=["*"],
            allow_headers=["*"],
        ),
    ],
)
```

Your middleware runs at a fixed point in the server's own list:

1. The server settles the request path: it adds a missing URL prefix and normalizes a trailing slash. Your middleware sees each path in one spelling.
2. Your middleware runs.
3. The server checks the caller's token, when `MCP_ENABLE_OAUTH_CLAIM_VALIDATION` is on.

Running before the token checks is what lets a CORS middleware answer a browser's preflight request, which carries no token. It cannot weaken those checks: they still run on every request your middleware passes on.

HTTP middleware applies to the `streamable-http` transport only.

## MCP middleware and instructions

An HTTP middleware sees requests. An MCP middleware sees what they mean: a tool call, a listing, a prompt. Use one to log or refuse tool calls, or to filter what a caller is shown. It is a FastMCP `Middleware`, added to the server object that `pre_server_start` receives:

```python
# dr_mcp/app/core/server_lifecycle.py
from typing import Any

from datarobot_genai_mcp.drmcp import BaseServerLifecycle
from fastmcp import FastMCP
from fastmcp.server.middleware import Middleware, MiddlewareContext


class AuditToolCalls(Middleware):
    async def on_call_tool(self, context: MiddlewareContext[Any], call_next: Any) -> Any:
        print(f"tool called: {context.message.name}")
        return await call_next(context)


class ServerLifecycle(BaseServerLifecycle):
    async def pre_server_start(self, mcp: FastMCP) -> None:
        mcp.add_middleware(AuditToolCalls())
        mcp.instructions = "Use the billing tools for anything about invoices."
```

`instructions` is the text an MCP client receives when it connects, and usually passes to its model. It works on both transports.

## Web server settings

`server.run()` in `app/main.py` passes `uvicorn_config` to uvicorn as it is:

```python
server.run(
    show_banner=True,
    loop_exception_handler=handle_asyncio_exception,
    uvicorn_config={"timeout_keep_alive": 75},
)
```

A common use is a keep-alive timeout longer than the idle timeout of a load balancer in front of the server. Host, port and log level come from `MCP_SERVER_HOST`, `MCP_SERVER_PORT` and `MCP_SERVER_LOG_LEVEL`: `host`, `port` or `log_level` in `uvicorn_config` stops the start with a message that names the setting to use.

## When you need to change the server's code

If no extension point covers what you need, edit the files under `dr_mcp/mcp_core/src`. Check the folder with `task dr_mcp:lint-core`. The template's own tests of this code are not copied into projects made from it, so your own tests are what check your change.

You then maintain that change. An update merges the template's new version with yours, and it can only conflict in a file that both sides changed. To keep those cases rare and small:

- Change as few files and lines as you can, and don't reformat or move files in `mcp_core`.
- Add a test for the behavior you changed, under `dr_mcp/app/tests/`. After an update, it tells you whether your change survived.
- Run `task dr_mcp:test` after every update. A merge can apply cleanly and still break behavior; your tests tell you.
- Open an issue in the template's repository that describes what you had to change. A change that many projects need belongs in an extension point.
