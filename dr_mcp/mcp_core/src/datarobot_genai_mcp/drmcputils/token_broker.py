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

"""Outbound tokens: who a request acts for, what it needs a token for, and who mints it.

A server that calls another server on a user's behalf never passes the caller's own
credential on. It asks a :class:`TokenBroker` for a token minted for that one target, on
behalf of the request's :class:`Principal`. A broker that cannot mint raises instead of
returning another credential. What the caller does with a refusal is its own choice: the
provider-token lookup in :mod:`drmcputils.auth` uses the token the caller sent for that
provider in its ``x-datarobot-<provider>-access-token`` header, and passes the refusal on
when the caller sent none.

- :class:`Principal`: the user a request acts for, whatever credential the caller used.
  A server sets it per request (:func:`set_current_principal`); tools read it with
  :func:`current_principal`.
- :class:`TokenTarget`: what the token is for: another MCP server, or a third-party
  provider's API (through the connect broker).
- :class:`TokenBroker`: ``get_token(principal, target) -> MintedToken``. A server
  installs one (:func:`install_token_broker`); :func:`connect_token` asks it.
- Refusals: :class:`ConsentRequiredError` (the user must connect an account or grant access
  first; carries the link to do it), :class:`NotGrantedError`, :class:`BrokerUnavailableError`.

This module must not import fastmcp: the drtools connector clients take their tokens from
here too, and they install without it.
"""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import field
from datetime import datetime
from typing import Literal
from typing import Protocol
from typing import runtime_checkable

PrincipalSource = Literal["api_key", "platform"]
"""How the caller signed in.

- ``api_key``: a DataRobot API key (directly, or the per-user GenAI key DataRobot adds).
- ``platform``: a DataRobot platform token, e.g. the impersonated token the Envoy gateway
  puts in ``Authorization`` for a browser session.
"""

TokenTargetKind = Literal["mcp_server", "provider"]

ConsentCode = Literal["connection_required", "grant_required", "reconnect_required"]
"""The three refusals a user can fix themselves, by following the consent link."""

PROVIDER_RESOURCE_PREFIX = "urn:datarobot:provider:"
"""A provider's resource name on the connect broker: ``urn:datarobot:provider:<id>``."""


@dataclass(frozen=True)
class Principal:
    """The user a request acts for, whatever credential the caller used.

    Minting needs only this, so a caller with an API key gets a minted token exactly
    like a caller with an Okta token.

    ``subject_token`` is a JWT the server has verified, or itself received from a gateway
    that verified it (Envoy's impersonated token), that a broker may exchange (RFC 8693).
    It is None for a caller that presented only an API key: a key is never a subject
    token. It is left out of ``repr``.
    """

    tenant_id: str
    org_id: str | None
    user_id: str
    subject_token: str | None = field(repr=False)
    source: PrincipalSource

    def __post_init__(self) -> None:
        if not self.tenant_id or not self.user_id:
            raise ValueError("A principal needs a tenant_id and a user_id.")


@dataclass(frozen=True)
class TokenTarget:
    """What a token is for.

    - ``mcp_server``: another MCP server. ``audience`` is the value the token's ``aud``
      must carry for that server; ``resource`` is its URL (RFC 8707), when known.
    - ``provider``: a third-party provider's API, through the connect broker.
      ``audience`` is ``urn:datarobot:provider:<id>``, e.g. ``atlassian``.

    ``scopes`` are kept sorted and without repeats, so equal targets compare equal.
    """

    kind: TokenTargetKind
    audience: str
    resource: str | None = None
    scopes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.audience:
            raise ValueError("A token target needs an audience.")
        object.__setattr__(self, "scopes", tuple(sorted(set(self.scopes))))

    @classmethod
    def for_provider(cls, provider_id: str, *, scopes: Sequence[str] = ()) -> TokenTarget:
        """Target a provider's API through the connect broker, e.g. ``for_provider("atlassian")``.

        Providers are OAuth authorities (``atlassian`` for Jira and Confluence, ``google``,
        ``microsoft``); the id goes to the broker unchanged.
        """
        if not provider_id:
            raise ValueError("A provider target needs a provider id.")
        return cls(
            kind="provider",
            audience=f"{PROVIDER_RESOURCE_PREFIX}{provider_id}",
            scopes=tuple(scopes),
        )


@dataclass(frozen=True)
class MintedToken:
    """A token minted for one target. ``access_token`` is left out of ``repr``."""

    access_token: str = field(repr=False)
    expires_at: datetime
    token_type: str = "Bearer"

    def __post_init__(self) -> None:
        if not self.access_token:
            raise ValueError("A minted token can't be empty.")
        if self.expires_at.tzinfo is None:
            raise ValueError("expires_at must be timezone-aware.")


@runtime_checkable
class TokenBroker(Protocol):
    """Mints a token for one target on behalf of one principal.

    Raises :class:`ConsentRequiredError`, :class:`NotGrantedError` or
    :class:`BrokerUnavailableError` instead of returning a token; a broker never returns
    another credential in its place. The provider-token lookup in :mod:`drmcputils.auth`
    then uses the caller's own per-provider header, if the caller sent one.
    """

    async def get_token(self, principal: Principal, target: TokenTarget) -> MintedToken: ...


class TokenBrokerError(Exception):
    """A broker did not mint. ``code`` says why; no token is ever part of the message."""

    code: str
    detail: str

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


class ConsentRequiredError(TokenBrokerError):
    """The user must connect an account, grant access, or reconnect before a token exists.

    ``consent_url`` is where they do it; a client shows it to them (an MCP URL
    elicitation, or the link in a tool error). ``missing_scopes`` lists what an existing
    connection lacks, when the broker says.
    """

    code: ConsentCode
    consent_url: str
    missing_scopes: tuple[str, ...]
    provider: str | None

    def __init__(
        self,
        code: ConsentCode,
        consent_url: str,
        *,
        missing_scopes: Sequence[str] = (),
        provider: str | None = None,
        detail: str = "",
    ) -> None:
        super().__init__(code, detail)
        self.consent_url = consent_url
        self.missing_scopes = tuple(missing_scopes)
        self.provider = provider


class NotGrantedError(TokenBrokerError):
    """The broker refused, and the user can't fix it by consenting.

    ``code`` is the broker's reason, e.g. ``not_owner``, ``executor_not_allowed``,
    ``invalid_subject_token``; or, raised before any broker is asked,
    ``no_principal`` (the request names no user) and ``no_broker`` (none is configured).
    """


class BrokerUnavailableError(TokenBrokerError):
    """The broker couldn't answer (down, timed out, over quota). ``retry_after`` is in
    seconds, when the broker said.
    """

    retry_after: float | None

    def __init__(
        self, code: str = "unavailable", detail: str = "", *, retry_after: float | None = None
    ) -> None:
        super().__init__(code, detail)
        self.retry_after = retry_after


# --- The principal of the current request -------------------------------------------

_current_principal: contextvars.ContextVar[Principal | None] = contextvars.ContextVar(
    "datarobot_genai_current_principal", default=None
)


def current_principal() -> Principal | None:
    """Return the principal the current request acts for, or None when it names no user."""
    return _current_principal.get()


def set_current_principal(principal: Principal | None) -> contextvars.Token[Principal | None]:
    """Set the current request's principal; pass the returned token to
    :func:`reset_current_principal` when the request ends.
    """
    return _current_principal.set(principal)


def reset_current_principal(token: contextvars.Token[Principal | None]) -> None:
    """Undo :func:`set_current_principal`."""
    _current_principal.reset(token)


@contextmanager
def use_principal(principal: Principal | None) -> Iterator[Principal | None]:
    """Run a block as *principal*: ``with use_principal(p): ...``."""
    token = set_current_principal(principal)
    try:
        yield principal
    finally:
        reset_current_principal(token)


# --- The broker this process uses -----------------------------------------------------

_installed_broker: list[TokenBroker] = []


def install_token_broker(broker: TokenBroker | None) -> None:
    """Make *broker* the one :func:`connect_token` and the connector clients use. A
    server installs it at startup; None removes it.
    """
    _installed_broker.clear()
    if broker is not None:
        _installed_broker.append(broker)


def installed_token_broker() -> TokenBroker | None:
    """Return the broker installed with :func:`install_token_broker`, or None."""
    return _installed_broker[0] if _installed_broker else None


def _require_broker_and_principal(broker: TokenBroker | None) -> tuple[TokenBroker, Principal]:
    broker = broker or installed_token_broker()
    if broker is None:
        raise NotGrantedError("no_broker", "This server has no token broker configured.")
    principal = current_principal()
    if principal is None:
        raise NotGrantedError("no_principal", "The request doesn't name a user to act for.")
    return broker, principal


async def connect_token(
    provider: str, *, scopes: Sequence[str] = (), broker: TokenBroker | None = None
) -> MintedToken:
    """Get a token for *provider*'s API (e.g. ``"atlassian"``), for the current request's user.

    Asks the installed broker (or *broker*). Raises :class:`ConsentRequiredError` when the
    user must connect an account or grant access first, :class:`NotGrantedError` with code
    ``no_broker`` or ``no_principal`` when there is no broker or no user, and the
    broker's own refusals otherwise.
    """
    found_broker, principal = _require_broker_and_principal(broker)
    return await found_broker.get_token(
        principal, TokenTarget.for_provider(provider, scopes=scopes)
    )
