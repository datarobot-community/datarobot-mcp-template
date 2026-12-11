# Developing custom tools

### Create a tool

Add custom tools under `dr_mcp/app/tools/`.

Example:

```python
# dr_mcp/app/tools/my_custom_tool.py
from typing import Annotated

import datarobot as dr
from datarobot_genai_mcp.drmcp import dr_mcp_tool
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult


@dr_mcp_tool(tags={"custom", "example"})
async def my_custom_tool(
    input_param: Annotated[str, "A required input string."],
    optional_param: Annotated[int, "Optional integer parameter."] = 10,
) -> ToolResult:
    """
    Example custom tool.

    Keep the description specific so the LLM can decide when to use the tool.
    """
    if not input_param.strip():
        raise ToolError("input_param cannot be empty.")

    # Example DataRobot API call.
    _ = dr.Project.list()

    return ToolResult(
        structured_content={
            "message": f"Processed {input_param!r} with {optional_param}"
        }
    )
```

### Tool best practices

- Use clear docstrings so the LLM can understand the tool's purpose.
- Add type hints for every parameter and the return value.
- Use `Annotated[...]` to provide short, helpful parameter descriptions.
- Raise `ToolError` for validation failures or expected runtime errors.
- Return structured results when possible so downstream consumers can parse them easily.
- Use descriptive tags to group related tools.

### Say what a tool does to its data

An MCP client can ask the user before it runs a tool, and it decides from two hints the tool gives: whether it only reads, and whether a write can change or remove something that already exists. Give both on the tool's decorator, as FastMCP's `annotations`:

```python
@dr_mcp_tool(
    tags={"custom", "example"},
    annotations={"readOnlyHint": False, "destructiveHint": True},
)
async def delete_report(...):
    ...
```

| The tool | `readOnlyHint` | `destructiveHint` |
|---|---|---|
| Only reads: lists, fetches, searches | `True` | `False` |
| Writes, but only adds something new: creates, uploads, starts a job | `False` | `False` |
| Can change or remove something that exists: updates, overwrites, deletes, stops | `False` | `True` |

A tool with several modes takes the hints of its strongest one. Without the hints, a client assumes the worst: not read-only, and possibly destructive. They are advice to the client and stop no call, so use scopes (below) for a tool that must be restricted. DataRobot's own tools all carry both hints.

### Restrict a tool with OAuth scopes

Require OAuth scopes on a tool with `require_scopes` on its `@dr_mcp_tool` decorator:

```python
from datarobot_genai_mcp.drmcp import dr_mcp_tool, require_scopes


@dr_mcp_tool(tags={"custom", "example"}, auth=require_scopes("mcp:tools:write"))
async def my_custom_tool(...):
    ...
```

All listed scopes are required, not any one of them. Enforcement only runs when the server has OAuth claim validation enabled; see [OAuth resource-server authentication](oauth_authentication.md) for the full configuration, including the equivalent `MCP_OAUTH_TAG_SCOPES_<TAG>` configuration-only alternative.

### Work with prompts, resources and routes

The server also loads modules from:

- `dr_mcp/app/prompts/`
- `dr_mcp/app/resources/`
- `dr_mcp/app/routes/`

These directories are already wired into the server in `app/main.py`. Add a module there and decorate its functions with `dr_mcp_prompt`, `dr_mcp_resource` or `dr_mcp_route`. See [Extending the server](extending_the_server.md) for an example of each, and for middleware.

### Update the server lifecycle

To add startup or shutdown behavior, edit the existing `ServerLifecycle` class in `dr_mcp/app/core/server_lifecycle.py`.

Common uses include:

- opening connections before the server starts
- validating configuration
- starting or stopping background work
- cleaning up resources during shutdown

The generated file already includes these hooks:

- `pre_server_start`
- `post_server_start`
- `pre_server_shutdown`

Add your logic inside those methods instead of replacing the lifecycle class entirely.