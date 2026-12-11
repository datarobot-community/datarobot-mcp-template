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

"""The error results a tool call can end with when a token broker refuses.

Each is a tool result with ``isError`` set, so the model sees it and can act (follow a
link, retry later), and a structured body a client can read:
``{"error": "<code>", "message": "...", ...}``.

- ``needs_connection``: the user must connect an account or grant access first;
  ``reason`` is ``connection_required``, ``grant_required`` or ``reconnect_required``, and
  ``consentUrl`` is where to do it.
- ``not_granted``: the token broker refused; ``reason`` is its code.
- ``broker_unavailable``: the token broker couldn't answer; ``retryAfter`` in seconds.
"""

from __future__ import annotations

from typing import Any

from fastmcp.tools import ToolResult
from mcp.types import TextContent

ProxyErrorCode = str


def tool_error_result(code: ProxyErrorCode, message: str, **fields: Any) -> ToolResult:
    """Build an ``isError`` tool result: ``{"error": code, "message": message, **fields}``.

    Fields that are None are left out. Never put a token in *message* or *fields*.
    """
    body = {"error": code, "message": message, **{k: v for k, v in fields.items() if v is not None}}
    return ToolResult(
        content=[TextContent(type="text", text=f"{code}: {message}")],
        structured_content=body,
        is_error=True,
    )
