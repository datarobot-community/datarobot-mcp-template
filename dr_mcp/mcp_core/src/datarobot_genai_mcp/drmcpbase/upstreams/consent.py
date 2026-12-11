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

"""Tell the user what a token broker refused, and how to fix it when they can.

A refused mint never becomes a call with another credential. It becomes a tool result:

- :class:`ConsentRequiredError`: ``needs_connection``, with the consent link. When the
  client supports URL elicitation (MCP 2025-11-25), the link is also sent as an
  ``elicitation/create`` request in URL mode, so the client can open it for the user.
  Either way the user connects or grants, then retries.
- :class:`NotGrantedError`: ``not_granted``, with the broker's reason.
- :class:`BrokerUnavailableError`: ``broker_unavailable``, with ``retryAfter``.

:class:`TokenRefusalMiddleware` does this for any tool that lets a refusal propagate,
e.g. a connector tool calling ``connect_token()``.
"""

from __future__ import annotations

import logging
import uuid

import mcp.types
from fastmcp.exceptions import ToolError
from fastmcp.server.context import Context
from fastmcp.server.middleware import CallNext
from fastmcp.server.middleware import Middleware
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools import ToolResult

from datarobot_genai_mcp.drmcpbase.upstreams.results import tool_error_result
from datarobot_genai_mcp.drmcputils.token_broker import BrokerUnavailableError
from datarobot_genai_mcp.drmcputils.token_broker import ConsentRequiredError
from datarobot_genai_mcp.drmcputils.token_broker import NotGrantedError
from datarobot_genai_mcp.drmcputils.token_broker import TokenBrokerError

logger = logging.getLogger(__name__)


def client_supports_url_elicitation(context: Context | None) -> bool:
    """Return True when the connected client declared ``elicitation.url``."""
    if context is None:
        return False
    try:
        params = context.session.client_params
    except Exception:  # noqa: BLE001 — no session (e.g. outside a request)
        return False
    elicitation = params.capabilities.elicitation if params is not None else None
    return elicitation is not None and getattr(elicitation, "url", None) is not None


def _consent_message(exc: ConsentRequiredError) -> str:
    what = f"your {exc.provider} account" if exc.provider else "your account"
    match exc.code:
        case "connection_required":
            return f"Connect {what} to continue, then try again."
        case "grant_required":
            return f"Allow this server to use {what}, then try again."
        case _:
            return f"Reconnect {what} to continue, then try again."


async def needs_connection_result(
    exc: ConsentRequiredError, context: Context | None = None
) -> ToolResult:
    """Build the ``needs_connection`` result, and elicit the consent link when possible."""
    message = _consent_message(exc)
    if context is not None and client_supports_url_elicitation(context):
        try:
            await context.session.elicit_url(
                message=message,
                url=exc.consent_url,
                elicitation_id=uuid.uuid4().hex,
                related_request_id=context.request_id,
            )
        except Exception as elicit_exc:  # noqa: BLE001 — the result below still has the link
            logger.info("URL elicitation was not delivered (%s).", type(elicit_exc).__name__)
    return tool_error_result(
        "needs_connection",
        f"{message} {exc.consent_url}",
        reason=exc.code,
        consentUrl=exc.consent_url,
        provider=exc.provider,
        missingScopes=list(exc.missing_scopes) or None,
    )


async def refusal_result(exc: TokenBrokerError, context: Context | None = None) -> ToolResult:
    """Build the tool result for any broker refusal."""
    if isinstance(exc, ConsentRequiredError):
        return await needs_connection_result(exc, context)
    if isinstance(exc, BrokerUnavailableError):
        return tool_error_result(
            "broker_unavailable",
            exc.detail or "The token broker is unavailable; try again later.",
            reason=exc.code,
            retryAfter=exc.retry_after,
        )
    detail = exc.detail or "The token broker refused."
    code = "not_granted" if isinstance(exc, NotGrantedError) else "token_error"
    return tool_error_result(code, detail, reason=exc.code)


def _refusal_in(exc: BaseException) -> TokenBrokerError | None:
    """Find a broker refusal in *exc* or its causes (FastMCP wraps tool errors)."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, TokenBrokerError):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None


class TokenRefusalMiddleware(Middleware):
    """Turns a broker refusal raised by any tool into its tool result (see module doc)."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[mcp.types.CallToolRequestParams],
        call_next: CallNext[mcp.types.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            return await call_next(context)
        except (TokenBrokerError, ToolError) as exc:
            refusal = _refusal_in(exc)
            if refusal is None:
                raise
            return await refusal_result(refusal, context.fastmcp_context)
