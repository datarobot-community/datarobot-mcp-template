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

"""Where a local, single-user MCP server gets its DataRobot credential.

A stdio MCP server (the packaged ``datarobot-mcp``) is one process with one
environment. The MCP client (Claude Code, Cursor) starts it once when a session
opens and keeps it until the session ends, so the credential comes from the
environment rather than from each request. The first of these that is set wins:

1. ``DATAROBOT_TOKEN_COMMAND``: a command that prints
   ``{"token": "...", "expires_at": "<RFC 3339>"}``. It runs at start and again
   before ``expires_at`` (minus a skew), one run at a time; the pattern of AWS
   ``credential_process`` and kubectl exec plugins. Use it for short-lived tokens.
2. ``DATAROBOT_API_TOKEN_FILE``: a file holding the token, re-read whenever its
   modification time changes. Something else (a sidecar, a parent process) keeps
   it fresh.
3. ``DATAROBOT_API_TOKEN``: a long-lived DataRobot API key, as today.

A token is never read from ``argv`` (visible in ``ps``) or from an MCP request's
``_meta``. Every token is sent to DataRobot as ``Bearer``.
"""

import json
import os
import shlex
import subprocess
import threading
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Protocol

from datarobot_genai_mcp.drmcputils.log_redaction import redact_secrets

TOKEN_COMMAND_ENV = "DATAROBOT_TOKEN_COMMAND"
TOKEN_FILE_ENV = "DATAROBOT_API_TOKEN_FILE"
TOKEN_ENV = "DATAROBOT_API_TOKEN"

LOCAL_TOKEN_SOURCE_PRECEDENCE: tuple[str, ...] = (TOKEN_COMMAND_ENV, TOKEN_FILE_ENV, TOKEN_ENV)
"""The credential variables in the order they are tried; the first one set wins."""


class NoLocalTokenSourceError(RuntimeError):
    """Raised when none of the credential variables is set."""

    def __init__(self) -> None:
        super().__init__(
            "No DataRobot credential found. Set one of: "
            f"{TOKEN_COMMAND_ENV} (a command that prints "
            '{"token": "...", "expires_at": "..."}), '
            f"{TOKEN_FILE_ENV} (a file holding the token), or "
            f"{TOKEN_ENV} (a DataRobot API key)."
        )


class TokenSourceError(RuntimeError):
    """Raised when a token source can't produce a token. The message never holds one."""


class LocalTokenSource(Protocol):
    """A source of the process's DataRobot token."""

    @property
    def env_var(self) -> str:
        """The variable this source was configured from."""
        ...

    def get_token(self) -> str:
        """Return a current token, refreshing it first if it is stale."""
        ...


class EnvTokenSource:
    """``DATAROBOT_API_TOKEN``: a long-lived key, read once."""

    env_var = TOKEN_ENV

    def __init__(self, token: str) -> None:
        self._token = token

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"

    def get_token(self) -> str:
        return self._token


class TokenFileSource:
    """``DATAROBOT_API_TOKEN_FILE``: a token re-read whenever the file's mtime changes."""

    env_var = TOKEN_FILE_ENV

    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._token: str | None = None
        self._mtime_ns: int | None = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(path={self.path!r})"

    def get_token(self) -> str:
        try:
            mtime_ns = os.stat(self.path).st_mtime_ns
        except OSError as e:
            raise TokenSourceError(
                f"Can't read {TOKEN_FILE_ENV} {self.path!r}: {e.strerror or e}."
            ) from None
        with self._lock:
            if self._token is None or mtime_ns != self._mtime_ns:
                try:
                    token = Path(self.path).read_text().strip()
                except OSError as e:
                    raise TokenSourceError(
                        f"Can't read {TOKEN_FILE_ENV} {self.path!r}: {e.strerror or e}."
                    ) from None
                if not token:
                    raise TokenSourceError(f"{TOKEN_FILE_ENV} {self.path!r} is empty.")
                self._token, self._mtime_ns = token, mtime_ns
            return self._token


class TokenCommandSource:
    """``DATAROBOT_TOKEN_COMMAND``: a command run at start and again before its token expires.

    The command prints ``{"token": "...", "expires_at": "<RFC 3339>"}`` on stdout.
    Without ``expires_at`` the token is kept for the life of the process. Runs are
    single-flight: concurrent callers wait for one run instead of starting their own.
    """

    env_var = TOKEN_COMMAND_ENV

    def __init__(
        self,
        command: str,
        *,
        refresh_skew_seconds: float = 60.0,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.command = command
        self.refresh_skew_seconds = refresh_skew_seconds
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at: float | None = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(command={self.command!r})"

    def get_token(self) -> str:
        # One lock for check-and-run: a caller arriving during a run waits for it and
        # takes its token instead of starting a second run.
        with self._lock:
            if self._token is None or self._is_stale():
                self._token, self._expires_at = self._run()
            return self._token

    def _is_stale(self) -> bool:
        return (
            self._expires_at is not None
            and time.time() >= self._expires_at - self.refresh_skew_seconds
        )

    def _run(self) -> tuple[str, float | None]:
        """Run the command (no shell) and parse ``{"token", "expires_at"}`` from stdout."""
        args = shlex.split(self.command)
        try:
            completed = subprocess.run(
                args, capture_output=True, text=True, timeout=self.timeout_seconds, check=False
            )
        except FileNotFoundError:
            raise TokenSourceError(
                f"{TOKEN_COMMAND_ENV}: {args[0] if args else '(empty)'!r} was not found."
            ) from None
        except subprocess.TimeoutExpired:
            raise TokenSourceError(
                f"{TOKEN_COMMAND_ENV} did not finish within {self.timeout_seconds:g}s."
            ) from None
        except OSError as e:
            raise TokenSourceError(
                f"{TOKEN_COMMAND_ENV}: can't run {args[0] if args else '(empty)'!r}: "
                f"{e.strerror or e}."
            ) from None
        if completed.returncode != 0:
            detail = (
                redact_secrets(completed.stderr.strip().splitlines()[-1])
                if completed.stderr.strip()
                else ""
            )
            raise TokenSourceError(
                f"{TOKEN_COMMAND_ENV} exited with status {completed.returncode}"
                + (f": {detail}" if detail else ".")
            )
        try:
            payload = json.loads(completed.stdout)
        except ValueError:
            raise TokenSourceError(
                f'{TOKEN_COMMAND_ENV} must print JSON: {{"token": "...", "expires_at": "..."}}.'
            ) from None
        token = payload.get("token") if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise TokenSourceError(f'{TOKEN_COMMAND_ENV} printed no "token".')
        return token.strip(), parse_expires_at(payload.get("expires_at"))


def parse_expires_at(value: object) -> float | None:
    """Read ``expires_at``: an RFC 3339 time or epoch seconds, as epoch seconds; None if absent.

    Raises
    ------
    TokenSourceError
        The value is neither.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            pass
        else:
            if moment.tzinfo is None:
                raise TokenSourceError(f'"expires_at" needs a UTC offset: {value!r}.')
            return moment.timestamp()
    raise TokenSourceError(
        f'"expires_at" must be an RFC 3339 time or epoch seconds, not {value!r}.'
    )


# The process's own credential source, when a local single-user server installed one.
_installed: list[LocalTokenSource] = []


def install_local_token_source(source: LocalTokenSource | None) -> None:
    """Make *source* the process's DataRobot credential (``None`` removes it).

    With the ``config`` auth strategy every DataRobot call then reads its token from
    *source*, so a refreshing source keeps working through a long session. The
    ``datarobot-mcp`` command installs the source it selected.
    """
    _installed.clear()
    if source is not None:
        _installed.append(source)


def installed_local_token_source() -> LocalTokenSource | None:
    """Return the installed source, or None."""
    return _installed[0] if _installed else None


def local_token_source_from_env(environ: Mapping[str, str] | None = None) -> LocalTokenSource:
    """Return the first configured source, in ``LOCAL_TOKEN_SOURCE_PRECEDENCE`` order.

    Blank values count as unset. Raises :class:`NoLocalTokenSourceError`, naming all
    three variables, when none is set.
    """
    env = os.environ if environ is None else environ
    if command := env.get(TOKEN_COMMAND_ENV, "").strip():
        return TokenCommandSource(command)
    if path := env.get(TOKEN_FILE_ENV, "").strip():
        return TokenFileSource(path)
    if token := env.get(TOKEN_ENV, "").strip():
        return EnvTokenSource(token)
    raise NoLocalTokenSourceError()
