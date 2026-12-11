# Copyright 2026 DataRobot, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The packaged DataRobot MCP server: DataRobot's own tools, to run alone or mount.

:func:`build_packaged_server` builds the server that the ``datarobot-mcp`` command
runs over stdio for one user, with one credential from its environment (see
:mod:`datarobot_genai_mcp.drmcputils.token_sources`). A team's own MCP server can serve
the same tools by mounting it in-process with
``create_mcp_server(packaged_tools=DatarobotPackagedTools(...))``; mounted, each
tool call uses the calling user's credential from the request.

Filters (``x-datarobot-mcp-*`` headers and their ``DATAROBOT_MCP_*`` defaults) are
applied once, by the server that serves the tools, never by the packaged server
itself.
"""

import asyncio
import importlib.util
import re
from collections.abc import Awaitable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TypeVar

from fastmcp import FastMCP

from datarobot_genai_mcp.drmcp.core.config import get_config

MAX_NAMESPACE_LENGTH = 20
"""A namespace this long keeps ``<namespace>_<tool>`` within 63 characters, since
DataRobot tool names are at most 40."""

_NAMESPACE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")


@dataclass(frozen=True)
class DatarobotPackagedTools:
    """Serve DataRobot's packaged tools from a team's own MCP server.

    Pass to ``create_mcp_server(packaged_tools=...)``, which mounts
    :func:`build_packaged_server` in-process.

    Attributes
    ----------
    tools:
        Which DataRobot tools to mount: the same tokens as ``datarobot-mcp --tools``
        (tool names, ``dr_*`` categories and buckets), comma-separated. None mounts
        every DataRobot tool but the Workload API ones (see ``workload_tools``).
        Connector tools (Jira, Google Drive, ...) are never part of the packaged
        server.
    namespace:
        None (the default) keeps each tool's own name, the one it has in
        ``datarobot-mcp`` and in DataRobot's hosted MCP server. A DataRobot tool named
        like one of the team's tools then fails startup, naming both; a namespace
        resolves it, and
        mounted tools are named ``<namespace>_<tool>``. Lower-case letters, digits and
        single underscores, starting with a letter, at most 20 characters.
    workload_tools:
        True also mounts the Workload API tools when ``tools`` is None. They are off
        by default because the Workload API serves only users with a GenAI Builder
        or Agentic Builder seat license. A ``tools`` list decides by itself: it
        mounts them when it names them (``dr_workload``, or a tool's name).
    """

    tools: str | None = None
    namespace: str | None = None
    workload_tools: bool = False

    def __post_init__(self) -> None:
        if self.namespace is not None and not (
            len(self.namespace) <= MAX_NAMESPACE_LENGTH and _NAMESPACE.fullmatch(self.namespace)
        ):
            raise ValueError(
                f"Invalid packaged-tools namespace {self.namespace!r}: use lower-case letters, "
                "digits and single underscores, starting with a letter, at most "
                f"{MAX_NAMESPACE_LENGTH} characters."
            )

    @classmethod
    def from_env(cls) -> "DatarobotPackagedTools | None":
        """Read ``DATAROBOT_PACKAGED_TOOLS`` (env or runtime parameter); None if unset or blank."""
        tools = (get_config().datarobot_packaged_tools or "").strip()
        return cls(tools=tools) if tools else None


PACKAGED_SERVER_NAME = "datarobot-packaged-tools"

# What the DataRobot tool families import beyond the lean [drmcp] extra.
_BUILTIN_EXTRA_MODULES = ("polars", "pyarrow", "datarobot_predict", "bs4", "dateutil", "aiohttp")

_T = TypeVar("_T")


def run_sync(awaitable: Awaitable[_T]) -> _T:
    """Run *awaitable* to completion from synchronous code, inside a running loop or not."""

    async def wait() -> _T:
        return await awaitable

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        loop_running = False
    else:
        loop_running = True
    if not loop_running:  # outside the except block, so errors don't chain onto it
        return asyncio.run(wait())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, wait()).result()


def _require_builtin_extra() -> None:
    missing = [name for name in _BUILTIN_EXTRA_MODULES if importlib.util.find_spec(name) is None]
    if missing:
        raise ImportError(
            "DataRobot's packaged tools need datarobot-genai-mcp[drmcp-builtin] "
            f"(missing: {', '.join(missing)}). Install it with: "
            'pip install "datarobot-genai-mcp[drmcp-builtin]"'
        )


def build_packaged_server(*, tools: str | None = None, workload_tools: bool = False) -> FastMCP:
    """Build the packaged DataRobot MCP server, with no process-wide side effects.

    The server holds the DataRobot tool families (``DATAROBOT_TOOL_TYPES``) and never
    a connector family, whatever the ``ENABLE_*_TOOLS`` flags say. The Workload API
    family is left out unless it is asked for, because the Workload API serves only
    users with a GenAI Builder or Agentic Builder seat license. It carries no
    filter transform of its own: whoever serves it applies the filters once.

    It leaves the credential configuration alone, because that is process-wide. The
    ``datarobot-mcp`` command sets ``AUTH_RESOLUTION_STRATEGY=config`` and checks for
    a credential before serving it; mounted in a team's server, the tools follow
    that server's strategy (``http``), so each call uses its caller's credential.
    DataRobot deployments and prompts are registered by the server that serves it
    (``datarobot-mcp`` does), not here.

    Parameters
    ----------
    tools:
        Which tools to register: tool names, ``dr_*`` categories and buckets,
        comma-separated, the same tokens as ``x-datarobot-mcp-tools``. None registers
        every DataRobot tool but the Workload API ones. A list registers what it
        names, the Workload API tools included.
    workload_tools:
        True also registers the Workload API tools when *tools* is None.

    Raises
    ------
    ImportError
        ``datarobot-genai-mcp[drmcp-builtin]`` is not installed; the message says how to
        install it.
    ValueError
        *tools* matches none of the packaged tools.
    """
    _require_builtin_extra()
    from datarobot_genai_mcp.drmcp.core.drtools_registry import load_tool_families
    from datarobot_genai_mcp.drmcp.core.mcp_instance import DataRobotMCP
    from datarobot_genai_mcp.drmcp.core.tool_config import DATAROBOT_TOOL_TYPES
    from datarobot_genai_mcp.drmcp.core.tool_config import ToolType
    from datarobot_genai_mcp.drmcpbase.fastmcp_transforms.utils import filter_tools_by_allowlist
    from datarobot_genai_mcp.drmcputils.categories import parse_tool_allowlist_header

    allowlist = parse_tool_allowlist_header(tools)
    # A tools list names what it wants, so every family is there for it to pick from.
    families = tuple(
        tool_type
        for tool_type in DATAROBOT_TOOL_TYPES
        if tool_type != ToolType.WORKLOAD or workload_tools or allowlist is not None
    )
    server = DataRobotMCP(name=PACKAGED_SERVER_NAME, on_duplicate="error")
    load_tool_families(families, server=server, strict=True)

    if allowlist is not None:
        registered = run_sync(server.list_tools(run_middleware=False))
        keep = {tool.name for tool in filter_tools_by_allowlist(registered, allowlist)}
        if not keep:
            raise ValueError(f"tools={tools!r} matches none of DataRobot's packaged tools.")
        for tool in registered:
            if tool.name not in keep:
                server.local_provider.remove_tool(tool.name)
    return server
