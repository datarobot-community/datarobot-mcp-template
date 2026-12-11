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


import contextvars
import logging

from datarobot_genai_mcp.drmcputils.constants import HEADER_TOKEN_CANDIDATE_NAMES
from datarobot_genai_mcp.drmcputils.credentials import AuthResolutionStrategy
from datarobot_genai_mcp.drmcputils.credentials import get_credentials
from datarobot_genai_mcp.drmcputils.exceptions import ToolError
from datarobot_genai_mcp.drmcputils.exceptions import ToolErrorKind
from datarobot_genai_mcp.drmcputils.token_broker import TokenBrokerError
from datarobot_genai_mcp.drmcputils.token_broker import connect_token
from datarobot_genai_mcp.drmcputils.token_broker import current_principal
from datarobot_genai_mcp.drmcputils.token_broker import installed_token_broker
from datarobot_genai_mcp.drmcputils.token_sources import installed_local_token_source

logger = logging.getLogger(__name__)

# Context variable for request headers. Set by RequestHeadersMiddleware for every
# HTTP request so drtools clients can resolve the API token in custom routes and tools.
_request_headers_ctx: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "request_headers", default=None
)


def set_request_headers(headers: dict[str, str]) -> None:
    """Inject request headers from any runtime adapter (FastMCP, Starlette, LangChain, tests)."""
    _request_headers_ctx.set({str(k).lower(): v for k, v in headers.items() if isinstance(v, str)})


def get_request_headers() -> dict[str, str]:
    """Return headers injected for the current request context."""
    return _request_headers_ctx.get() or {}


def oauth_access_token_header_name(header_segment: str) -> str:
    """Build ``x-datarobot-<segment>-access-token`` from *header_segment* (normalized)."""
    segment = header_segment.strip().lower().replace("_", "-")
    return f"x-datarobot-{segment}-access-token"


def _parse_optional_bearer_token(raw: str) -> str | None:
    value = str(raw).strip()
    if not value:
        return None
    bearer_prefix = "bearer "
    if value.lower().startswith(bearer_prefix):
        value = value[len(bearer_prefix) :].strip()
    return value or None


def _safe_request_headers() -> dict[str, str]:
    try:
        return get_request_headers()
    except Exception:
        return {}


def _resolve_by_strategy(
    *,
    strategy: AuthResolutionStrategy,
    header_value: str | None,
    config_value: str | None,
) -> str | None:
    """Return header or config value per ``auth_resolution_strategy``."""
    if strategy == AuthResolutionStrategy.HTTP:
        return header_value
    return config_value


def resolve_datarobot_token() -> str | None:
    """Resolve the DataRobot API token according to ``auth_resolution_strategy``."""
    creds = get_credentials()
    strategy = creds.auth_resolution_strategy

    if strategy == AuthResolutionStrategy.HTTP:
        return _extract_token_from_headers(_safe_request_headers())

    return process_datarobot_token()


def process_datarobot_token() -> str | None:
    """Return the process's own DataRobot token, or None.

    An installed local token source (``DATAROBOT_TOKEN_COMMAND`` or
    ``DATAROBOT_API_TOKEN_FILE``, read again as it refreshes) when a single-user
    server such as ``datarobot-mcp`` installed one, else ``DATAROBOT_API_TOKEN``.

    Raises
    ------
    TokenSourceError
        The installed source can't produce a token.
    """
    source = installed_local_token_source()
    if source is not None:
        return source.get_token() or None
    return get_credentials().datarobot.datarobot_api_token or None


def resolve_secret(header_name: str, config_value: str) -> str | None:
    """Resolve a secret from request headers and/or config per ``auth_resolution_strategy``."""
    creds = get_credentials()
    strategy = creds.auth_resolution_strategy

    use_headers = strategy != AuthResolutionStrategy.CONFIG
    header_value = (
        _extract_header_value(_safe_request_headers(), header_name) if use_headers else None
    )

    use_config = strategy != AuthResolutionStrategy.HTTP
    config_secret = (config_value or None) if use_config else None

    return _resolve_by_strategy(
        strategy=strategy,
        header_value=header_value,
        config_value=config_secret,
    )


def _extract_header_value(headers: dict[str, str], header_name: str) -> str | None:
    lowered = {
        str(k).lower(): v for k, v in headers.items() if isinstance(v, str) and str(v).strip()
    }

    candidates = [header_name]
    if header_name.startswith("x-") and not header_name.startswith("x-datarobot-"):
        candidates.append(f"x-datarobot-{header_name[2:]}")
    elif not header_name.startswith("x-datarobot-"):
        candidates.append(f"x-datarobot-{header_name}")

    for name in candidates:
        key = str(name).lower()
        if value := lowered.get(key):
            return value
    return None


def resolve_oauth_access_token_from_headers(header_segment: str) -> str | None:
    """Read ``x-datarobot-<segment>-access-token`` for *header_segment* (raw or Bearer)."""
    raw = _extract_header_value(
        _safe_request_headers(), oauth_access_token_header_name(header_segment)
    )
    return _parse_optional_bearer_token(raw) if raw else None


async def get_oauth_access_token_with_header_fallback(
    provider_type: str,
    *,
    display_name: str,
    access_token_header_segment: str,
) -> str | ToolError:
    """Resolve the caller's access token for a third-party provider (``http`` strategy only).

    When a token broker is installed (see :func:`install_token_broker`) and the request
    names a user (a current principal), the broker is asked first. If it can't mint one,
    the ``x-datarobot-<segment>-access-token`` request header is used when the caller
    sent it; with no header the broker's refusal (``needs_connection``, ``not_granted``)
    goes out unchanged, so the client can show the consent link. Without a broker or a
    named user the token comes from that header alone.
    """
    header = oauth_access_token_header_name(access_token_header_segment)
    if get_credentials().auth_resolution_strategy == AuthResolutionStrategy.CONFIG:
        return ToolError(
            f"{display_name} does not support auth_resolution_strategy=config. Use "
            f"auth_resolution_strategy=http and pass an access token via the {header} header.",
            kind=ToolErrorKind.AUTHENTICATION,
        )

    header_token = resolve_oauth_access_token_from_headers(access_token_header_segment)
    if installed_token_broker() is not None and current_principal() is not None:
        try:
            minted = await connect_token(provider_type.strip())
        except TokenBrokerError:
            if header_token:
                return header_token
            raise
        return minted.access_token

    if header_token:
        return header_token

    return ToolError(
        f"No access token for {display_name}. Pass one via the {header} header.",
        kind=ToolErrorKind.AUTHENTICATION,
    )


def _extract_token_from_headers(headers: dict[str, str]) -> str | None:
    for candidate_name in HEADER_TOKEN_CANDIDATE_NAMES:
        auth_header = headers.get(candidate_name)
        if not auth_header or not isinstance(auth_header, str):
            continue

        token = _strip_auth_scheme(auth_header)
        if token:
            return token
    return None


def _strip_auth_scheme(raw: str) -> str:
    """Remove a leading ``Bearer`` or ``Token`` scheme (any case, any whitespace after it).

    ``Authorization: Token <key>`` is as valid as ``Bearer <key>``; keeping the word would
    send DataRobot ``Bearer Token <key>``.
    """
    value = raw.strip()
    scheme, _, rest = value.partition(" ")
    if scheme.lower() in ("bearer", "token"):
        return rest.strip()
    return value
