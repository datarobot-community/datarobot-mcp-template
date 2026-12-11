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

"""
DataRobot MCP Server Library.

A reusable library for building Model Context Protocol (MCP) servers with DataRobot integration.

Every public name is imported on first use (PEP 562), so importing this package loads
nothing: no server configuration is read, no ``.env`` is loaded and the test utilities
(which need ``openai``) are not imported until something asks for them. That lets a
command such as ``datarobot-mcp`` set its environment before any configuration is built.
"""

import importlib
from typing import TYPE_CHECKING
from typing import Any

# Public name -> module that defines it.
_EXPORTS: dict[str, str] = {
    # Main server
    "DataRobotMCPServer": "datarobot_genai_mcp.drmcp.core.dr_mcp_server",
    "create_mcp_server": "datarobot_genai_mcp.drmcp.core.dr_mcp_server",
    "BaseServerLifecycle": "datarobot_genai_mcp.drmcp.core.dr_mcp_server",
    # Packaged DataRobot tools (run alone as datarobot-mcp, or mounted)
    "DatarobotPackagedTools": "datarobot_genai_mcp.drmcp.packaged_server",
    "build_packaged_server": "datarobot_genai_mcp.drmcp.packaged_server",
    # Configuration
    "get_config": "datarobot_genai_mcp.drmcp.core.config",
    "MCPServerConfig": "datarobot_genai_mcp.drmcp.core.config",
    # Credentials
    "get_credentials": "datarobot_genai_mcp.drmcputils.credentials",
    "ToolsAuthCredentials": "datarobot_genai_mcp.drmcputils.credentials",
    # Constants
    "RUNTIME_PARAM_ENV_VAR_NAME_PREFIX": "datarobot_genai_mcp.drmcputils.constants",
    # User extensibility
    "request_user_dr_sdk": "datarobot_genai_mcp.drmcputils.clients.datarobot",
    "dr_mcp_tool": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "dr_mcp_prompt": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "PromptInitArguments": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "dr_mcp_resource": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "ResourceInitArguments": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "dr_mcp_route": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "register_tools": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    "require_scopes": "datarobot_genai_mcp.drmcpbase.oauth_scopes",
    "ToolKwargs": "datarobot_genai_mcp.drmcp.core.mcp_instance",
    # Utilities
    "MCPLogging": "datarobot_genai_mcp.drmcp.core.logging",
    "filter_tools_by_tags": "datarobot_genai_mcp.drmcp.core.utils",
    # Test utilities
    "get_dr_mcp_server_url": "datarobot_genai_mcp.drmcp.test_utils.mcp_utils_ete",
    "get_headers": "datarobot_genai_mcp.drmcp.test_utils.mcp_utils_ete",
    "ete_test_mcp_session": "datarobot_genai_mcp.drmcp.test_utils.mcp_utils_ete",
    "DRLLMGatewayMCPClient": "datarobot_genai_mcp.drmcp.test_utils.clients.dr_gateway",
    "ETETestExpectations": "datarobot_genai_mcp.drmcp.test_utils.tool_base_ete",
    "ToolBaseE2E": "datarobot_genai_mcp.drmcp.test_utils.tool_base_ete",
    "ToolCallTestExpectations": "datarobot_genai_mcp.drmcp.test_utils.tool_base_ete",
    "integration_test_mcp_session": "datarobot_genai_mcp.drmcp.test_utils.mcp_utils_integration",
    "dr_mcp_integration_tool": "datarobot_genai_mcp.drmcp.core.mcp_instance",
}

__all__ = list(_EXPORTS)

if TYPE_CHECKING:
    from datarobot_genai_mcp.drmcp.core.config import MCPServerConfig
    from datarobot_genai_mcp.drmcp.core.config import get_config
    from datarobot_genai_mcp.drmcp.core.dr_mcp_server import BaseServerLifecycle
    from datarobot_genai_mcp.drmcp.core.dr_mcp_server import DataRobotMCPServer
    from datarobot_genai_mcp.drmcp.core.dr_mcp_server import create_mcp_server
    from datarobot_genai_mcp.drmcp.core.logging import MCPLogging
    from datarobot_genai_mcp.drmcp.core.mcp_instance import PromptInitArguments
    from datarobot_genai_mcp.drmcp.core.mcp_instance import ResourceInitArguments
    from datarobot_genai_mcp.drmcp.core.mcp_instance import ToolKwargs
    from datarobot_genai_mcp.drmcp.core.mcp_instance import dr_mcp_integration_tool
    from datarobot_genai_mcp.drmcp.core.mcp_instance import dr_mcp_prompt
    from datarobot_genai_mcp.drmcp.core.mcp_instance import dr_mcp_resource
    from datarobot_genai_mcp.drmcp.core.mcp_instance import dr_mcp_route
    from datarobot_genai_mcp.drmcp.core.mcp_instance import dr_mcp_tool
    from datarobot_genai_mcp.drmcp.core.mcp_instance import register_tools
    from datarobot_genai_mcp.drmcp.core.utils import filter_tools_by_tags
    from datarobot_genai_mcp.drmcp.packaged_server import DatarobotPackagedTools
    from datarobot_genai_mcp.drmcp.packaged_server import build_packaged_server
    from datarobot_genai_mcp.drmcp.test_utils.clients.dr_gateway import DRLLMGatewayMCPClient
    from datarobot_genai_mcp.drmcp.test_utils.mcp_utils_ete import ete_test_mcp_session
    from datarobot_genai_mcp.drmcp.test_utils.mcp_utils_ete import get_dr_mcp_server_url
    from datarobot_genai_mcp.drmcp.test_utils.mcp_utils_ete import get_headers
    from datarobot_genai_mcp.drmcp.test_utils.mcp_utils_integration import (
        integration_test_mcp_session,
    )
    from datarobot_genai_mcp.drmcp.test_utils.tool_base_ete import ETETestExpectations
    from datarobot_genai_mcp.drmcp.test_utils.tool_base_ete import ToolBaseE2E
    from datarobot_genai_mcp.drmcp.test_utils.tool_base_ete import ToolCallTestExpectations
    from datarobot_genai_mcp.drmcpbase.oauth_scopes import require_scopes
    from datarobot_genai_mcp.drmcputils.clients.datarobot import request_user_dr_sdk
    from datarobot_genai_mcp.drmcputils.constants import RUNTIME_PARAM_ENV_VAR_NAME_PREFIX
    from datarobot_genai_mcp.drmcputils.credentials import ToolsAuthCredentials
    from datarobot_genai_mcp.drmcputils.credentials import get_credentials


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value  # resolve each name once
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
