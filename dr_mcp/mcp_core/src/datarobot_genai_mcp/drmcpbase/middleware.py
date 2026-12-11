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

"""FastMCP middleware utilities shared across DataRobot MCP servers.

These middleware classes are runtime-specific (FastMCP). Callers inject a header hook
so each server can wire its own token resolution (for example ``drmcputils.auth``).
"""

import logging
from collections.abc import Callable
from typing import Any

from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware

logger = logging.getLogger(__name__)

HeaderInjector = Callable[[dict[str, str]], None]


def read_http_headers() -> dict[str, str]:
    """Return current FastMCP HTTP headers, including authorization headers."""
    # fastmcp 3.x strips authorization headers by default; include them for auth
    return get_http_headers(include_all=True)


class RequestHeadersMiddleware(Middleware):
    """Read FastMCP request headers and forward them to an injector callback."""

    def __init__(self, inject_headers: HeaderInjector) -> None:
        self._inject_headers = inject_headers

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        headers = _safe_read_http_headers()
        self._inject_headers(headers)
        return await call_next(context)


def _safe_read_http_headers() -> dict[str, str]:
    try:
        return read_http_headers()
    except Exception as exc:
        logger.warning("Failed to read HTTP headers: %s", exc, exc_info=True)
        return {}
