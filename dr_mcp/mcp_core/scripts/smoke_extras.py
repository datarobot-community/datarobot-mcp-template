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

"""Smoke-test one extra in an environment that installs that extra and nothing else.

Usage, from this folder, in a throw-away environment that leaves nothing behind here::

    uv run --isolated --no-project --with ".[<extra>]" python scripts/smoke_extras.py <extra>

For each extra it checks that what the extra is for works, and that the libraries it
promises to leave out are not installed (they would mean a dependency crept back in).
"""

import asyncio
import importlib
import importlib.util
import pkgutil
import subprocess
import sys
from pathlib import Path

# Import names of the heavy libraries the split moved out of the lean server.
DATAROBOT_TOOL_LIBS = ("polars", "pyarrow", "datarobot_predict", "bs4")
CONNECTOR_TOOL_LIBS = ("tavily", "perplexity", "pypdf")
OTHER_HEAVY_LIBS = ("openai", "grpc")


def _absent(*names: str) -> None:
    present = [name for name in names if importlib.util.find_spec(name) is not None]
    if present:
        raise SystemExit(f"FAIL: installed but should not be: {', '.join(present)}")


def _import_package(name: str, skip: tuple[str, ...] = ()) -> None:
    """Import a package and every module below it, except those under ``skip``."""
    root = importlib.import_module(f"datarobot_genai_mcp.{name}")
    skipped = tuple(f"{root.__name__}.{part}" for part in skip)
    for module in pkgutil.walk_packages(root.__path__, root.__name__ + "."):
        if not module.name.startswith(skipped):
            importlib.import_module(module.name)


def _import_family(family: str) -> None:
    spec = importlib.util.find_spec("datarobot_genai_mcp.drtools")
    assert spec is not None and spec.submodule_search_locations
    drtools_dir = Path(next(iter(spec.submodule_search_locations)))
    for path in sorted((drtools_dir / family).glob("*.py")):
        importlib.import_module(f"datarobot_genai_mcp.drtools.{family}.{path.stem}")


def smoke_drmcputils() -> None:
    """Check the base install: the auth helpers import, with no server framework."""
    # drmcputils.routes is Starlette middleware, which [drmcpbase] brings.
    _import_package("drmcputils", skip=("routes",))
    _absent("starlette", "fastmcp", *DATAROBOT_TOOL_LIBS, *CONNECTOR_TOOL_LIBS, *OTHER_HEAVY_LIBS)


def smoke_drmcpbase() -> None:
    """Check the framework pieces the shared packages build on import, with no tool library."""
    _import_package("drmcputils")
    _import_package("drmcpbase")
    _absent(*DATAROBOT_TOOL_LIBS, *CONNECTOR_TOOL_LIBS, *OTHER_HEAVY_LIBS)


def smoke_drmcp() -> None:
    """Check the lean server: a user-tools-only MCP server builds, with no tool library."""
    from datarobot_genai_mcp.drmcp import create_mcp_server
    from datarobot_genai_mcp.drmcp import dr_mcp_tool

    @dr_mcp_tool()
    async def smoke_tool() -> str:
        """Prove a user tool registers."""
        return "ok"

    server = create_mcp_server(transport="stdio")
    names = set(asyncio.run(server.get_tools()))
    assert names == {"smoke_tool"}, names
    _absent(*DATAROBOT_TOOL_LIBS, *CONNECTOR_TOOL_LIBS, *OTHER_HEAVY_LIBS)


def smoke_drmcp_builtin() -> None:
    """Check the packaged server: DataRobot's tools build, and the command starts."""
    from datarobot_genai_mcp.drmcp import build_packaged_server

    server = build_packaged_server()
    tools = asyncio.run(server.list_tools(run_middleware=False))
    assert len(tools) > 50, len(tools)
    # Both names: `uvx` runs the one named like the package when the line names none.
    for command in ("datarobot-mcp", "datarobot-genai-mcp"):
        help_text = subprocess.run(
            [command, "--help"], check=True, capture_output=True, text=True
        ).stdout
        assert "DATAROBOT_TOKEN_COMMAND" in help_text, command
    _absent(*CONNECTOR_TOOL_LIBS, *OTHER_HEAVY_LIBS)


def smoke_drtools_datarobot() -> None:
    """Check the DataRobot tool families import."""
    from datarobot_genai_mcp.drmcp.core.tool_config import DATAROBOT_TOOL_TYPES

    for tool_type in DATAROBOT_TOOL_TYPES:
        _import_family(tool_type.value)
    _absent(*CONNECTOR_TOOL_LIBS)


def smoke_drtools_websearch() -> None:
    """Check the web search tool families import, without the rest of the connectors."""
    from datarobot_genai_mcp.drmcp.core.tool_config import ToolType

    for tool_type in (ToolType.TAVILY, ToolType.PERPLEXITY):
        _import_family(tool_type.value)
    _absent("pypdf", *DATAROBOT_TOOL_LIBS)


def smoke_drtools_connectors() -> None:
    """Check the connector tool families import."""
    from datarobot_genai_mcp.drmcp.core.tool_config import CONNECTOR_TOOL_TYPES

    for tool_type in CONNECTOR_TOOL_TYPES:
        _import_family(tool_type.value)
    _absent(*DATAROBOT_TOOL_LIBS)


def smoke_drtools() -> None:
    """Check every tool family imports."""
    from datarobot_genai_mcp.drmcp.core.tool_config import CONNECTOR_TOOL_TYPES
    from datarobot_genai_mcp.drmcp.core.tool_config import DATAROBOT_TOOL_TYPES

    for tool_type in (*DATAROBOT_TOOL_TYPES, *CONNECTOR_TOOL_TYPES):
        _import_family(tool_type.value)


SMOKES = {
    "drmcputils": smoke_drmcputils,
    "drmcpbase": smoke_drmcpbase,
    "drmcp": smoke_drmcp,
    "drmcp-builtin": smoke_drmcp_builtin,
    "drtools-datarobot": smoke_drtools_datarobot,
    "drtools-websearch": smoke_drtools_websearch,
    "drtools-connectors": smoke_drtools_connectors,
    "drtools": smoke_drtools,
}


def main() -> None:
    extra = sys.argv[1] if len(sys.argv) == 2 else ""
    if extra not in SMOKES:
        raise SystemExit(f"usage: smoke_extras.py {{{','.join(SMOKES)}}}")
    SMOKES[extra]()
    print(f"OK: [{extra}]")


if __name__ == "__main__":
    main()
