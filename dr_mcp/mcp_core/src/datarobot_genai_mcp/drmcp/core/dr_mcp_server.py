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

import asyncio
import glob
import importlib
import logging
import os
import traceback
from collections.abc import Callable
from collections.abc import Coroutine
from collections.abc import Iterable
from collections.abc import Sequence
from http import HTTPStatus
from typing import Any

import requests
from fastmcp import FastMCP
from fastmcp.prompts import Prompt
from fastmcp.resources import Resource
from fastmcp.tools import Tool
from starlette.middleware import Middleware

from datarobot_genai_mcp.drmcp.core.lineage.enums import LRSEnvVarIsNotSetError
from datarobot_genai_mcp.drmcp.core.lineage.manager import LineageManager
from datarobot_genai_mcp.drmcp.core.middleware import GeneralOAuthClaimValidationMiddleware
from datarobot_genai_mcp.drmcp.core.middleware import OAuthJWTTokenHandlerMiddleware
from datarobot_genai_mcp.drmcp.core.middleware import OAuthMCPToolCallScopeValidationMiddleware
from datarobot_genai_mcp.drmcp.core.middleware import initialize_request_headers_middleware
from datarobot_genai_mcp.drmcp.core.oauth_scopes import wire_scopes
from datarobot_genai_mcp.drmcp.packaged_server import DatarobotPackagedTools
from datarobot_genai_mcp.drmcp.packaged_server import build_packaged_server
from datarobot_genai_mcp.drmcp.packaged_server import run_sync
from datarobot_genai_mcp.drmcpbase.fastmcp_transforms import register_mcp_catalog_transform
from datarobot_genai_mcp.drmcpbase.fastmcp_transforms import set_default_filter_headers
from datarobot_genai_mcp.drmcpbase.fastmcp_transforms import unfiltered_catalog_provider
from datarobot_genai_mcp.drmcpbase.fastmcp_transforms.utils import MCP_ENABLE_DYNAMIC_TOOLS_HEADER
from datarobot_genai_mcp.drmcpbase.fastmcp_transforms.utils import MCP_MODE_HEADER
from datarobot_genai_mcp.drmcpbase.fastmcp_transforms.utils import MCP_TOOLS_HEADER
from datarobot_genai_mcp.drmcputils.credentials import get_credentials
from datarobot_genai_mcp.drmcputils.log_redaction import REDACTED
from datarobot_genai_mcp.drmcputils.log_redaction import redact_secrets
from datarobot_genai_mcp.drmcputils.routes import TrailingSlashNormalizer

from .clients import RequestHeadersMiddleware
from .config import MCPServerConfig
from .config import get_config
from .constants import MCP_PATH_ENDPOINT
from .dr_mcp_server_logo import app_release_version
from .dr_mcp_server_logo import log_server_custom_banner
from .drtools_registry import load_tool_families
from .dynamic_prompts.register import register_prompts_from_datarobot_prompt_management
from .dynamic_tools.deployment.register import register_tools_of_datarobot_deployments
from .exceptions import MovedImportError
from .exceptions import ProjectModuleImportError
from .logging import MCPLogging
from .mcp_instance import find_project_route_clashes
from .mcp_instance import mcp
from .oauth_metadata import build_protected_resource_metadata_config
from .routes import register_routes
from .routes_utils import MountPathOptional
from .routes_utils import prefix_mount_path
from .server_life_cycle import BaseServerLifecycle
from .telemetry import OtelASGIMiddleware
from .telemetry import initialize_telemetry
from .tool_config import TOOL_CONFIGS
from .tool_config import is_tool_enabled
from .tool_config import tool_types_from_names

# What asyncio calls with the loop and the error's context (loop.set_exception_handler).
LoopExceptionHandler = Callable[[asyncio.AbstractEventLoop, dict[str, Any]], object]

# Imports a project written for an earlier template still has, and what replaced them
# (the old library, FastMCP 3 and the MCP SDK 1 module paths).
_MOVED_IMPORTS = {
    "datarobot_genai": (
        "`from datarobot_genai.drmcp import ...` is now `from datarobot_genai_mcp.drmcp import ...`"
    ),
    "fastmcp.tools.tool": (
        "`from fastmcp.tools.tool import ToolResult` is now `from fastmcp.tools import ToolResult`"
    ),
    "fastmcp.prompts.prompt": (
        "`from fastmcp.prompts.prompt import ...` is now `from fastmcp.prompts import ...`"
    ),
    "fastmcp.resources.resource": (
        "`from fastmcp.resources.resource import ...` is now `from fastmcp.resources import ...`"
    ),
    "mcp.server.fastmcp": (
        "`from mcp.server.fastmcp import FastMCP` is now `from fastmcp import FastMCP`"
    ),
}


def _moved_import_fix(missing_module: str | None) -> str | None:
    """Return what to write instead when the missing module is one that moved."""
    for old_name, fix in _MOVED_IMPORTS.items():
        if missing_module == old_name or (missing_module or "").startswith(f"{old_name}."):
            return fix
    return None


def _import_failure_fix(error: ImportError) -> str:
    """Say what to change when a project module cannot be imported."""
    if isinstance(error, ModuleNotFoundError):
        return (
            f"Add the package that provides `{error.name}` to the project's dependencies "
            "(or remove the import)"
        )
    return (
        f"Check that the installed version of `{error.name}` provides that name, "
        "or change the import"
    )


def _import_modules_from_dir(directory: str, package_prefix: str) -> None:
    """Import every module in a directory of the project (its tools, prompts or resources).

    A module that cannot be imported stops the start: skipping it would give a server
    that starts healthy without the tools it defines. The error names the file, the
    missing module or name, and what to change; a name an earlier template provided
    elsewhere gets its new spelling.
    """
    if not os.path.exists(directory):
        logging.debug(f"Directory does not exist: {directory}")
        return

    for file in glob.glob(os.path.join(directory, "*.py")):
        if os.path.basename(file) != "__init__.py":
            module_name = f"{package_prefix}.{os.path.splitext(os.path.basename(file))[0]}"
            try:
                importlib.import_module(module_name)
            except ImportError as e:
                fix = _moved_import_fix(e.name)
                if fix is not None:
                    raise MovedImportError(
                        f"{module_name} cannot be loaded: it imports `{e.name}`, which this "
                        f"server no longer provides. {fix}. Change the import in {file} "
                        "and start again."
                    ) from e
                raise ProjectModuleImportError(
                    f"{module_name} cannot be loaded from {file}: {e}. "
                    f"{_import_failure_fix(e)}, then start again."
                ) from e


# What uvicorn takes from the server's own settings, by the setting that decides it.
UVICORN_KEYS_FROM_SETTINGS = {
    "host": "MCP_SERVER_HOST",
    "port": "MCP_SERVER_PORT",
    "log_level": "MCP_SERVER_LOG_LEVEL",
}


def get_ordered_list_of_starlette_middlewares(
    project_middleware: Sequence[Middleware] = (),
) -> list[Middleware]:
    """Return the HTTP middleware the server is served with, outermost first.

    ``project_middleware`` is the project's own (``create_mcp_server(http_middleware=...)``).
    """
    return [
        # Outermost: a request that arrives without the URL_PREFIX (a workload, a
        # readiness probe) is given it, so everything below sees one spelling.
        Middleware(MountPathOptional),
        # Serve the MCP mount and every shared REST route with
        # or without a trailing slash — a 307 would carry a
        # container-local Location that breaks behind the
        # directAccess gateway. It reads the registered
        # spellings off this app's own router, so it needs no
        # configuring and follows a URL_PREFIX mount for free.
        # Before the header middleware, so its MCP-path skip sees
        # the normalized path.
        Middleware(TrailingSlashNormalizer),
        # The project's own. After the two above, so it sees each path in one spelling;
        # before authentication, so it can answer a browser's CORS preflight or turn a
        # caller away first. It cannot weaken the checks below: they still run after it.
        *project_middleware,
        Middleware(OAuthJWTTokenHandlerMiddleware),
        Middleware(GeneralOAuthClaimValidationMiddleware),
        Middleware(OAuthMCPToolCallScopeValidationMiddleware),
        # Request headers in context for REST routes only (skips MCP path).
        Middleware(RequestHeadersMiddleware),
        Middleware(OtelASGIMiddleware),
    ]


# The longest error message a startup warning quotes; the rest is in the debug traceback.
_MAX_LOGGED_MESSAGE = 500


def _redact(text: str, known_secrets: Iterable[str]) -> str:
    """Remove the server's own secrets, whatever their shape, then anything secret-shaped.

    The DataRobot SDK's 401 error, for one, quotes the key it was given.
    """
    for secret in known_secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return redact_secrets(text)


def _describe_failure(error: BaseException, known_secrets: Iterable[str] = ()) -> str:
    """Name an error for a log line: its class, any HTTP status, and its redacted message."""
    status = getattr(error, "status_code", None)
    label = type(error).__name__
    if isinstance(status, int):
        label = f"{label}, HTTP {status}"
    message = _redact(str(error), known_secrets)
    if len(message) > _MAX_LOGGED_MESSAGE:
        message = f"{message[:_MAX_LOGGED_MESSAGE]}..."
    return f"{label}: {message}" if message else label


def _startup_failure_hint(error: BaseException) -> str:
    """Say in plain words what a failed startup step most likely needs."""
    if getattr(error, "status_code", None) in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        return (
            "DataRobot refused this server's API key: it may be expired or invalid, or its "
            "owner deactivated or without access. Update DATAROBOT_API_TOKEN and start again."
        )
    if isinstance(error, (ConnectionError, requests.exceptions.ConnectionError)):
        return (
            "Could not reach DataRobot. Check DATAROBOT_ENDPOINT, the network connection "
            "and any VPN, then start again."
        )
    return "Set APP_LOG_LEVEL=DEBUG to log the traceback."


def _filter_header_defaults(config: MCPServerConfig) -> dict[str, str]:
    """Turn the DATAROBOT_MCP_* settings into defaults for the matching filter headers.

    Raises
    ------
    ValueError
        ``DATAROBOT_MCP_MODE`` is set to something other than ``tools`` or ``search``.
    """
    defaults: dict[str, str] = {}
    mode = config.datarobot_mcp_mode
    if isinstance(mode, str) and mode.strip():
        if mode.strip().lower() not in ("tools", "search"):
            raise ValueError(f"DATAROBOT_MCP_MODE must be 'tools' or 'search', not {mode!r}.")
        defaults[MCP_MODE_HEADER] = mode.strip().lower()
    tools = config.datarobot_mcp_tools
    if isinstance(tools, str) and tools.strip():
        defaults[MCP_TOOLS_HEADER] = tools
    dynamic_tools = config.datarobot_mcp_enable_dynamic_tools
    if isinstance(dynamic_tools, bool):
        defaults[MCP_ENABLE_DYNAMIC_TOOLS_HEADER] = "true" if dynamic_tools else "false"
    return defaults


def get_http_app_options(http_middleware: Sequence[Middleware] = ()) -> dict[str, Any]:
    """Return the options that shape the served HTTP app (routes and middleware).

    Shared by ``run`` and the tests that build the app with ``http_app``, so the
    app under test is the app that is served. ``http_middleware`` is the project's own.
    """
    return {
        "transport": "http",
        "middleware": get_ordered_list_of_starlette_middlewares(http_middleware),
        "stateless_http": True,
        "path": prefix_mount_path(MCP_PATH_ENDPOINT),
    }


class DataRobotMCPServer:
    """
    DataRobot MCP server implementation using FastMCP framework.

    This server can be extended by providing custom configuration, credentials,
    and lifecycle handlers.
    """

    def __init__(
        self,
        mcp: FastMCP,
        transport: str = "streamable-http",
        config_factory: Callable[[], Any] | None = None,
        credentials_factory: Callable[[], Any] | None = None,
        lifecycle: BaseServerLifecycle | None = None,
        additional_module_paths: list[tuple[str, str]] | None = None,
        load_native_mcp_tools: bool = False,
        *,
        native_tool_types: Sequence[str] | None = None,
        enable_dynamic_tools: bool = True,
        enable_dynamic_prompts: bool = True,
        enable_lineage_sync: bool = True,
        packaged_tools: DatarobotPackagedTools | None = None,
        http_middleware: Sequence[Middleware] | None = None,
    ):
        """
        Initialize the server.

        Args:
            mcp: FastMCP instance
            transport: Transport type ("streamable-http" or "stdio")
            config_factory: Optional factory function for user config
            credentials_factory: Optional factory function for user credentials
            lifecycle: Optional lifecycle handler (defaults to BaseServerLifecycle())
            additional_module_paths: Optional list of (directory, package_prefix) tuples for
                loading additional modules
            load_native_mcp_tools: If True, load tools from drtools (default False)
            native_tool_types: Load exactly these drtools families (``ToolType`` values such
                as ``"predictive"``), ignoring ``load_native_mcp_tools`` and the
                ``ENABLE_*_TOOLS`` flags. A family that fails to import raises.
            enable_dynamic_tools: False skips registering deployments as tools at startup,
                whatever the env flag says, and the ``/registeredDeployments*`` routes.
            enable_dynamic_prompts: False skips registering Prompt Management prompts at
                startup, whatever the env flag says, and the ``/registeredPrompts*`` routes.
            enable_lineage_sync: False skips the startup MCP lineage sync. It also needs
                ``MCP_LINEAGE_ENABLED`` (default true) to run.
            packaged_tools: Mount DataRobot's packaged tools in-process (see
                :class:`DatarobotPackagedTools`). Needs ``datarobot-genai-mcp[drmcp-builtin]``.
            http_middleware: The project's own Starlette middleware for the served HTTP
                app, outermost first. It runs once the request path is settled and
                before the server authenticates the caller.
        """
        self._native_tool_types = (
            tool_types_from_names(native_tool_types) if native_tool_types is not None else None
        )
        self._enable_dynamic_tools = enable_dynamic_tools
        self._enable_dynamic_prompts = enable_dynamic_prompts
        self._enable_lineage_sync = enable_lineage_sync
        self._packaged_tools = packaged_tools
        self._http_middleware = tuple(http_middleware or ())

        # Initialize config and logging
        self._config = get_config()
        MCPLogging(self._config.app_log_level)
        self._logger = logging.getLogger(self.__class__.__name__)
        self._logger.info(f"Config initialized: {self._config}")

        # Initialize credentials
        self._credentials = get_credentials()
        self._logger.info("Credentials initialized")

        self._user_config = config_factory() if config_factory else None
        self._logger.info(f"User config initialized: {redact_secrets(str(self._user_config))}")
        self._user_credentials = credentials_factory() if credentials_factory else None
        self._logger.info("User credentials initialized")

        # Initialize lifecycle
        self._lifecycle = lifecycle if lifecycle else BaseServerLifecycle()
        self._logger.info("Lifecycle initialized")

        self._mcp = mcp
        self._mcp_transport = transport

        # Configure MCP server capabilities
        self._configure_mcp_capabilities()

        # Initialize telemetry
        initialize_telemetry(mcp)

        # Hand each tool call's headers to drmcputils.auth for token resolution
        initialize_request_headers_middleware(mcp)

        register_mcp_catalog_transform(mcp)
        # DATAROBOT_MCP_MODE / _TOOLS / _ENABLE_DYNAMIC_TOOLS: server-level defaults for
        # the filter headers; a request's own headers still win.
        set_default_filter_headers(_filter_header_defaults(self._config))

        # drtools families: exactly native_tool_types when given (a family that can't
        # load is an error), else the ENABLE_*_TOOLS flags when load_native_mcp_tools is
        # set (a family that can't load is a warning).
        if self._native_tool_types is not None:
            self._logger.info(
                "Loading tool families: %s", ", ".join(t.value for t in self._native_tool_types)
            )
            self._loaded_tool_types = load_tool_families(
                self._native_tool_types, server=mcp, strict=True
            )
        elif load_native_mcp_tools:
            self._logger.info("Loading native MCP tools")
            enabled = [t for t in TOOL_CONFIGS if is_tool_enabled(t, self._config)]
            self._loaded_tool_types = load_tool_families(enabled, server=mcp)
        else:
            self._loaded_tool_types = []

        # The project's release, for the start banner: read from its project file.
        self.release_version = app_release_version(additional_module_paths)

        # Load additional recipe user modules if provided
        if additional_module_paths:
            for directory, package_prefix in additional_module_paths:
                self._logger.info(f"Loading additional modules from {directory}")
                _import_modules_from_dir(directory, package_prefix)

        # DataRobot's packaged tools, mounted in-process: last, so the team's own tools
        # are registered and a name clash can be reported.
        if packaged_tools is not None:
            self._mount_packaged_tools(packaged_tools)

        # Register HTTP routes if using streamable-http transport
        if transport == "streamable-http":
            register_routes(
                self._mcp,
                loaded_tool_types=self._loaded_tool_types,
                dynamic_tools=self._enable_dynamic_tools,
                dynamic_prompts=self._enable_dynamic_prompts,
            )
            clashes = find_project_route_clashes(self._mcp)
            if clashes:
                raise ValueError(
                    "A route of this project would answer in another route's place: "
                    + "; ".join(clashes)
                    + ". Give it another path."
                )
            # Building the published OAuth metadata is what validates it, so
            # build it once now: an incomplete Cross-Application Access block
            # becomes a startup warning naming the missing variables, rather
            # than a surprise on the first discovery request. The deployment
            # tooling rejects a partial set outright before it ever ships;
            # this covers containers configured by hand. Deliberately not a
            # hard failure — the block is optional metadata, and refusing to
            # start would turn a typo in it into a full outage.
            build_protected_resource_metadata_config()

    def _configure_mcp_capabilities(self) -> None:
        """Declare the capabilities this server adds to FastMCP's."""
        # capabilities.prompts.listChanged: prompts are registered and removed at runtime.
        self._mcp._mcp_server.notification_options.prompts_changed = True
        # capabilities.experimental.dynamic_prompts. Set on the FastMCP server, which
        # merges it into both the `initialize` response and the newer `server/discover`
        # one; the discover path never calls create_initialization_options.
        self._mcp.experimental_capabilities = {
            **self._mcp.experimental_capabilities,
            "dynamic_prompts": {"enabled": True},
        }

    def run(
        self,
        show_banner: bool = False,
        loop_exception_handler: LoopExceptionHandler | None = None,
        uvicorn_config: dict[str, Any] | None = None,
    ) -> None:
        """Run the DataRobot MCP server synchronously.

        ``loop_exception_handler`` is set on the event loop the server serves on, for a
        caller that wants its own handling of errors raised in that loop's tasks.

        ``uvicorn_config`` is handed to uvicorn as it is (``timeout_keep_alive``, TLS
        files and so on). Host, port and log level come from the server's settings, so
        naming one of them here is refused.
        """
        taken = sorted(set(uvicorn_config or ()) & set(UVICORN_KEYS_FROM_SETTINGS))
        if taken:
            settings = ", ".join(UVICORN_KEYS_FROM_SETTINGS[key] for key in taken)
            raise ValueError(
                f"uvicorn_config cannot set {', '.join(taken)}: the server takes "
                f"{'it' if len(taken) == 1 else 'them'} from {settings}. Set "
                f"{'that' if len(taken) == 1 else 'those'} instead and remove "
                f"{'it' if len(taken) == 1 else 'them'} from uvicorn_config."
            )
        try:
            # Startup steps that use the server's own credential. Each is best effort:
            # a failure (a revoked key, an unreachable API) is one warning, never a
            # stopped server.
            # enable_dynamic_tools / enable_dynamic_prompts switch registration off
            # whatever the MCP_SERVER_REGISTER_DYNAMIC_*_ON_STARTUP flags say.
            dynamic_tools = (
                self._enable_dynamic_tools
                and self._config.mcp_server_register_dynamic_tools_on_startup
            )
            dynamic_prompts = (
                self._enable_dynamic_prompts
                and self._config.mcp_server_register_dynamic_prompts_on_startup
            )
            if not self._credentials.has_datarobot_credentials():
                wants_credentials = dynamic_tools or dynamic_prompts or self._lineage_sync_enabled()
                if wants_credentials:
                    self._logger.warning(
                        "DataRobot credentials not configured; skipping dynamic tool/prompt "
                        "registration and MCP lineage sync. The server will start with only "
                        "statically registered items."
                    )
            else:
                if dynamic_tools:
                    self._logger.info("Registering dynamic tools from deployments...")
                    self._run_startup_step(
                        "Dynamic tool registration", register_tools_of_datarobot_deployments
                    )

                if dynamic_prompts:
                    self._logger.info("Registering dynamic prompts from prompt management...")
                    self._run_startup_step(
                        "Dynamic prompt registration",
                        register_prompts_from_datarobot_prompt_management,
                    )

                if self._lineage_sync_enabled():
                    self._sync_lineage()

            # Execute pre-server start actions
            asyncio.run(self._lifecycle.pre_server_start(self._mcp))

            # List registered tools, prompts, and resources before starting server
            tools = asyncio.run(self._mcp.list_tools())
            prompts = asyncio.run(self._mcp.list_prompts())
            resources = asyncio.run(self._mcp.list_resources())

            tools_count = len(tools)
            prompts_count = len(prompts)
            resources_count = len(resources)

            self._logger.info(f"Registered tools: {tools_count}")
            for tool in tools:
                self._logger.info(f" > {tool.name}")
            self._logger.info(f"Registered prompts: {prompts_count}")
            for prompt in prompts:
                self._logger.info(f" > {prompt.name}")
            self._logger.info(f"Registered resources: {resources_count}")
            for resource in resources:
                self._logger.info(f" > {resource.name}")

            # Wire OAuth scope declarations last, once every component exists:
            # the dynamic ones registered above, plus anything pre_server_start
            # added. Wiring earlier leaves later components undeclared while
            # looking configured. The scope-validation middleware enforces
            # these declarations per tools/call.
            asyncio.run(wire_scopes(self._mcp))

            # Create event loop for async operations
            loop = asyncio.new_event_loop()
            if loop_exception_handler is not None:
                loop.set_exception_handler(loop_exception_handler)
            asyncio.set_event_loop(loop)

            async def run_server(show_banner: bool = show_banner) -> None:
                # Start server in background based on transport type

                if show_banner:
                    log_server_custom_banner(
                        self._mcp,
                        self._mcp_transport,
                        port=self._config.mcp_server_port,
                        tools_count=tools_count,
                        prompts_count=prompts_count,
                        resources_count=resources_count,
                        release_version=self.release_version,
                    )

                if self._mcp_transport == "stdio":
                    server_task = asyncio.create_task(self._mcp.run_stdio_async(show_banner=False))
                elif self._mcp_transport == "streamable-http":
                    server_task = asyncio.create_task(
                        self._mcp.run_http_async(
                            **get_http_app_options(self._http_middleware),
                            uvicorn_config=uvicorn_config,
                            show_banner=False,
                            port=self._config.mcp_server_port,
                            log_level=self._config.mcp_server_log_level,
                            host=self._config.mcp_server_host,
                        )
                    )
                else:
                    raise ValueError(f"Unsupported transport: {self._mcp_transport}")

                # Give the server a moment to initialize
                await asyncio.sleep(1)

                # Execute post-server start actions
                await self._lifecycle.post_server_start(self._mcp)

                # Wait for server to complete
                await server_task

            # Start the server
            self._logger.info("Starting MCP server...")
            try:
                loop.run_until_complete(run_server(show_banner=show_banner))
            except KeyboardInterrupt:
                self._logger.info("Server interrupted by user")
            finally:
                # Execute pre-shutdown actions
                self._logger.info("Shutting down server...")
                loop.run_until_complete(self._lifecycle.pre_server_shutdown(self._mcp))
                loop.close()

        except Exception as e:
            self._logger.error(f"Server error: {e}")
            raise

    def _mount_packaged_tools(self, packaged: DatarobotPackagedTools) -> None:
        """Mount DataRobot's packaged tools on this server.

        Without a namespace each tool keeps its own name, so a team tool with the same
        name would shadow it silently; that stops startup instead, naming both.
        """
        packaged_server = build_packaged_server(
            tools=packaged.tools, workload_tools=packaged.workload_tools
        )
        packaged_names = {
            tool.name for tool in run_sync(packaged_server.list_tools(run_middleware=False))
        }
        if packaged.namespace is None:
            own_names = {tool.name for tool in run_sync(unfiltered_catalog_provider(self._mcp)())}
            if clashes := sorted(own_names & packaged_names):
                raise ValueError(
                    "These tools are both this server's and DataRobot's packaged tools: "
                    f"{', '.join(clashes)}. Rename yours, or mount the packaged tools under "
                    "a namespace, e.g. DatarobotPackagedTools(namespace='dr')."
                )
        self._mcp.mount(packaged_server, namespace=packaged.namespace)
        self._logger.info(
            "Mounted %d of DataRobot's packaged tools%s",
            len(packaged_names),
            f" as {packaged.namespace}_<tool>" if packaged.namespace else "",
        )

    def _lineage_sync_enabled(self) -> bool:
        """Lineage runs unless ``enable_lineage_sync`` or ``MCP_LINEAGE_ENABLED`` turns it off."""
        return self._enable_lineage_sync and bool(self._config.mcp_lineage_enabled)

    def _sync_lineage(self) -> None:
        """Sync tools and prompts to the deployment's MCP lineage records. Never fails startup."""
        try:
            lineage_manager = LineageManager(self._mcp)
            asyncio.run(lineage_manager.sync_mcp_tools())
            asyncio.run(lineage_manager.sync_mcp_prompts())
            self._logger.info("Sync with MCP lineage")
        except LRSEnvVarIsNotSetError as error:
            self._logger.warning(f"MCP item metadata is not sync. {str(error)}")
        except Exception as error:
            self._log_startup_failure(
                "MCP lineage sync", error, "Set MCP_LINEAGE_ENABLED=false to turn it off."
            )

    def _run_startup_step(self, name: str, step: Callable[[], Coroutine[Any, Any, Any]]) -> None:
        """Run an optional startup step; a failure is logged once and never stops startup."""
        try:
            asyncio.run(step())
        except Exception as error:
            self._log_startup_failure(name, error)

    def _log_startup_failure(self, name: str, error: BaseException, extra: str = "") -> None:
        """Warn once, with the redacted message and a hint; the traceback goes to debug.

        Every text is redacted here rather than left to the log formatter, so the server's
        key stays out of any handler, including one the project installs itself.
        """
        secrets = self._known_secrets()
        self._logger.warning(
            "%s failed (%s); the server starts without it. %s",
            name,
            _describe_failure(error, secrets),
            " ".join(filter(None, (_startup_failure_hint(error), extra))),
        )
        self._logger.debug(
            "%s failure traceback:\n%s",
            name,
            _redact("".join(traceback.format_exception(error)), secrets),
        )

    def _known_secrets(self) -> list[str]:
        """Return the secrets this server holds, to remove from error text before logging."""
        token = self._credentials.datarobot.datarobot_api_token
        return [token] if isinstance(token, str) and token else []

    async def get_tools(self) -> dict[str, Tool]:
        return {t.name: t for t in await self._mcp.list_tools()}

    async def get_prompts(self) -> dict[str, Prompt]:
        return {p.name: p for p in await self._mcp.list_prompts()}

    async def get_resources(self) -> dict[str, Resource]:
        return {r.name: r for r in await self._mcp.list_resources()}


def create_mcp_server(
    config_factory: Callable[[], Any] | None = None,
    credentials_factory: Callable[[], Any] | None = None,
    lifecycle: BaseServerLifecycle | None = None,
    additional_module_paths: list[tuple[str, str]] | None = None,
    transport: str = "streamable-http",
    load_native_mcp_tools: bool = False,
    *,
    native_tool_types: Sequence[str] | None = None,
    enable_dynamic_tools: bool = True,
    enable_dynamic_prompts: bool = True,
    enable_lineage_sync: bool = True,
    packaged_tools: DatarobotPackagedTools | None = None,
    http_middleware: Sequence[Middleware] | None = None,
) -> DataRobotMCPServer:
    """
    Create a DataRobot MCP server.

    Args:
        config_factory: Optional factory function for user config
        credentials_factory: Optional factory function for user credentials
        lifecycle: Optional lifecycle handler
        additional_module_paths: Optional list of (directory, package_prefix) tuples
        transport: Transport type ("streamable-http" or "stdio")
        load_native_mcp_tools: If True, load tools from drtools (default False)
        native_tool_types: Load exactly these drtools families (``ToolType`` values such as
            ``"predictive"``), ignoring ``load_native_mcp_tools`` and the ``ENABLE_*_TOOLS``
            flags. A family that fails to import raises.
        enable_dynamic_tools: False skips registering deployments as tools at startup and
            the ``/registeredDeployments*`` routes (default True)
        enable_dynamic_prompts: False skips registering Prompt Management prompts at startup
            and the ``/registeredPrompts*`` routes (default True)
        enable_lineage_sync: False skips the startup MCP lineage sync (default True; it also
            needs ``MCP_LINEAGE_ENABLED``, default true)
        packaged_tools: Mount DataRobot's packaged tools in-process, e.g.
            ``DatarobotPackagedTools(tools="dr_predictive")`` or
            ``DatarobotPackagedTools.from_env()``. Needs ``datarobot-genai-mcp[drmcp-builtin]``.
        http_middleware: Your own Starlette middleware for the served HTTP app, e.g.
            ``[Middleware(CORSMiddleware, allow_origins=[...])]``. It runs once the
            request path is settled and before the server authenticates the caller.

    Returns
    -------
        Configured DataRobotMCPServer instance

    Example:
        ```python
        # Basic usage with defaults
        server = create_mcp_server()
        server.run()

        # With custom configuration
        from myapp.config import get_my_config
        from myapp.lifecycle import MyLifecycle

        server = create_mcp_server(
            config_factory=get_my_config,
            lifecycle=MyLifecycle(),
            additional_module_paths=[
                ("/path/to/my/tools", "myapp.tools"),
                ("/path/to/my/prompts", "myapp.prompts"),
            ]
        )
        server.run()
        ```
    """
    # Use the global mcp instance that tools are registered with

    return DataRobotMCPServer(
        mcp=mcp,
        transport=transport,
        config_factory=config_factory,
        credentials_factory=credentials_factory,
        lifecycle=lifecycle,
        additional_module_paths=additional_module_paths,
        load_native_mcp_tools=load_native_mcp_tools,
        native_tool_types=native_tool_types,
        enable_dynamic_tools=enable_dynamic_tools,
        enable_dynamic_prompts=enable_dynamic_prompts,
        enable_lineage_sync=enable_lineage_sync,
        packaged_tools=packaged_tools,
        http_middleware=http_middleware,
    )
