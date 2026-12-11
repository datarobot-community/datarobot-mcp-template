# Copyright 2025 DataRobot, Inc.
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

"""Registry loader for drtools functions decorated with tool_metadata."""

import importlib
import logging
from collections.abc import Callable
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from datarobot_genai_mcp.drmcpbase.dynamic_tools.enums import DataRobotMCPToolCategory
from datarobot_genai_mcp.drmcputils.feature_flags import FeatureFlag
from datarobot_genai_mcp.drmcputils.feature_flags import is_tool_feature_enabled
from datarobot_genai_mcp.drmcputils.tool_gallery import DRTOOLS_PRIVATE_METADATA_KEYS
from datarobot_genai_mcp.drtools.core import get_registered_tools

from .clients import setup_and_return_dr_api_client_with_static_config_in_container
from .mcp_instance import add_dr_tool
from .mcp_instance import mcp
from .tool_config import CONNECTOR_TOOL_TYPES
from .tool_config import TOOL_CONFIGS
from .tool_config import WEB_SEARCH_TOOL_TYPES
from .tool_config import ToolType

logger = logging.getLogger(__name__)


def _static_account_flag_enabled(feature_flag_name: str) -> bool:
    """Evaluate a DR entitlement for the MCP container's static account.

    drmcp's registry has no request user at registration time, so it gates
    against the application-static container account. DataRobot's hosted MCP
    server passes a per-user evaluator to the same :func:`is_tool_feature_enabled`
    helper.
    """
    client = setup_and_return_dr_api_client_with_static_config_in_container()
    return FeatureFlag.is_enabled(feature_flag_name, client=client)


def register_drtools_function(
    func: Callable, metadata: dict[str, Any], *, server: FastMCP | None = None
) -> None:
    """Register a drtools tool function with an MCP server (the global one by default).

    If ``metadata`` contains a ``feature_flag`` key, the named DR entitlement
    is evaluated for the static container account at registration time via the
    shared :func:`is_tool_feature_enabled` policy. When the flag is disabled —
    or the check raises for any reason (DR API unavailable, network failure,
    flag not provisioned) — registration is skipped (fail-closed) so the tool
    does not appear in ``list_tools``. The gating policy lives in drtools so
    the hosted MCP server's per-user registry reuses it; only the client differs.

    Args:
        func: The function to register
        metadata: Tool metadata (tags, name, description, feature_flag, etc.)
        server: Where to register it; the global server when None
    """
    metadata = dict(metadata)
    feature_flag = metadata.pop("feature_flag", None)
    if not is_tool_feature_enabled(feature_flag, evaluator=_static_account_flag_enabled):
        logger.debug(
            "skipping registration of %s — feature flag %s disabled or unavailable",
            func.__name__,
            feature_flag,
        )
        return

    # Strip private @tool_metadata keys that must not reach the MCP client
    # (UI/gallery metadata and server-side registration hints).
    for key in DRTOOLS_PRIVATE_METADATA_KEYS:
        metadata.pop(key, None)

    # @tool_metadata declares tags as an ordered tuple (the gallery reports them in
    # declaration order); FastMCP wants a set.
    if metadata.get("tags") is not None:
        metadata["tags"] = set(metadata["tags"])

    add_dr_tool(server or mcp, func, DataRobotMCPToolCategory.BUILT_IN_TOOL, **metadata)

    logger.debug(f"Registered drtools tool: {func.__name__}")


def install_hint(module_name: str) -> str:
    """Name the extra that installs the libraries a drtools module needs."""
    family = module_name.removeprefix("datarobot_genai_mcp.drtools.").split(".")[0]
    if family in {tool_type.value for tool_type in WEB_SEARCH_TOOL_TYPES}:
        extra = "drtools-websearch"
    elif family in {tool_type.value for tool_type in CONNECTOR_TOOL_TYPES}:
        extra = "drtools-connectors"
    else:
        extra = "drmcp-builtin"
    return f'install "datarobot-genai-mcp[{extra}]"'


def load_drtools_registry(
    module_name: str, *, server: FastMCP | None = None, strict: bool = False
) -> bool:
    """Load and register all tools from a drtools module; return whether it loaded.

    Args:
        module_name: Full module name (e.g., 'datarobot_genai_mcp.drtools.vdb.tools')
        server: Where to register the tools; the global server when None
        strict: Raise when the module can't be imported (its libraries aren't
            installed) instead of logging a warning and skipping its tools

    Raises
    ------
    ImportError
        With ``strict``, when the module can't be imported; the message names the
        extra to install.
    """
    try:
        # Import the module first to trigger the @tool_metadata decorators
        if module_name.startswith("datarobot_genai_mcp.drtools.core."):
            logger.debug(f"Skipping module: {module_name}")
            return True

        logger.debug(f"Importing module: {module_name}")
        importlib.import_module(module_name)

        # Register each tool defined in this module
        tool_count = 0
        for func, metadata in get_registered_tools():
            if func.__module__ == module_name:
                register_drtools_function(func, metadata, server=server)
                tool_count += 1

        logger.debug(f"Registered {tool_count} tools from {module_name}")
        return True

    except ImportError as e:
        hint = install_hint(module_name)
        if strict:
            raise ImportError(
                f"Can't load the tools in {module_name} ({e}); {hint} to use them."
            ) from e
        logger.warning("Skipping the tools in %s (%s); %s to use them.", module_name, e, hint)
        return False
    except Exception as e:
        if strict:
            raise
        logger.error(f"Error loading drtools registry from {module_name}: {e}")
        return False


_DRTOOLS_DIR = Path(__file__).resolve().parents[2] / "drtools"


def load_tool_families(
    tool_types: Iterable[ToolType], *, server: FastMCP | None = None, strict: bool = False
) -> list[ToolType]:
    """Register the tools of each drtools family; return the families that loaded.

    Args:
        tool_types: The families to load.
        server: Where to register the tools; the global server when None.
        strict: Raise if a family can't be loaded (its libraries aren't installed, or
            it has no tools) instead of logging a warning and skipping it.
    """
    loaded = []
    for tool_type in tool_types:
        tool_config = TOOL_CONFIGS[tool_type]
        directory = _DRTOOLS_DIR / tool_config["directory"]
        if not directory.is_dir():
            if strict:
                raise ValueError(f"The {tool_type.value!r} tool family has no tools to load.")
            logger.debug("No %s tools to load (%s)", tool_type.value, directory)
            continue
        modules = sorted(path.stem for path in directory.glob("*.py") if path.stem != "__init__")
        results = [
            load_drtools_registry(
                f"{tool_config['package_prefix']}.{module}", server=server, strict=strict
            )
            for module in modules
        ]
        if all(results):
            loaded.append(tool_type)
    return loaded
