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

# User configuration
ARG UID=1000
ARG GID=1000
ARG UNAME=appuser

# Single-stage image: DataRobot remote builds pay for each FROM and cross-stage
# COPY; multi-stage added a second base pull and an extra tree copy/chown without
# helping cache much on ephemeral CI stacks. Keep deps-before-app COPY for layer
# reuse when lockfiles are unchanged.
# Python 3.15: the same base and minor as the "[DataRobot] Python 3 MCP" execution environment.
# BASE_IMAGE is a build arg so a local build can use another mirror of the same image.
# The tag is not pinned on purpose, as in DataRobot's execution environments: fixes to
# the base image (OpenSSL, Python, OS packages) arrive at the next build without a
# manual bump, and the FIPS checks below fail the build if the new base breaks them.
# For reproducible builds, pin a digest through the build arg:
#   --build-arg BASE_IMAGE=datarobot/mirror_chainguard_datarobot.com_python-fips:3.15-dev@sha256:<digest>
ARG BASE_IMAGE=datarobot/mirror_chainguard_datarobot.com_python-fips:3.15-dev
# The tag is in the build arg's default, which hadolint doesn't read.
# hadolint ignore=DL3006
FROM ${BASE_IMAGE}

ARG UID
ARG GID
ARG UNAME

# Root by its numeric uid: hadolint DL3066 requires numeric user ids
USER 0

RUN addgroup -g "$GID" "$UNAME" && \
    adduser -D -u "$UID" -G "$UNAME" -s /bin/sh "$UNAME"

# The MCP server code is source under mcp_core/src; it is never installed, only imported.
WORKDIR /opt/code
ENV HOME=/opt/code \
    PYTHONPATH=/opt/code:/opt/code/mcp_core/src \
    PATH="/opt/venv/bin:${PATH}"

# Pin uv by digest (linux/amd64). Update via: docker buildx imagetools inspect ghcr.io/astral-sh/uv:latest
COPY --from=ghcr.io/astral-sh/uv@sha256:21fedfa1151bb363a6cb32e4a34a032e26f02b3e9e288a96f126ac27d3b472d6 /uv /uvx /usr/local/bin/

ENV UV_PROJECT=/opt/code \
    UV_PROJECT_ENVIRONMENT=/opt/venv

# Dependencies first — lockfile layer caches when pyproject.toml/uv.lock are unchanged.
# Third-party packages only: the app (--no-install-project) and the MCP server code
# (`package = false` in pyproject.toml) run via PYTHONPATH, so a change to either never
# rebuilds this layer (see start_server.sh for pinned EE).
COPY pyproject.toml uv.lock ./
# FIPS 140-3: cryptography builds from source against the image's OpenSSL instead of the
# PyPI wheel, which bundles its own OpenSSL and so runs outside the FIPS provider. The
# toolchain and cargo home come and go in this one RUN so they don't ship in a layer.
# (No grpcio in this lock: datarobot-genai-mcp exports OpenTelemetry over HTTP only.)
# --compile-bytecode: a container compiles nothing at start, which halves the start on
# one CPU (measured: 4.5 s to 2.1 s).
# hadolint ignore=DL3018
RUN apk add --no-cache rust openssl-dev && \
    CARGO_HOME=/tmp/cargo uv sync --frozen --no-install-project \
      --no-progress --color never --compile-bytecode \
      --no-cache --no-binary-package cryptography && \
    apk del --no-cache rust openssl-dev && \
    rm -rf /tmp/cargo && \
    chown -R "${UID}:${GID}" /opt/venv

# FIPS 140-3: drop OpenSSL's legacy provider from the image's config. With it
# active, MD5 and MD4 are served for security use. default_properties = fips=yes stays,
# so plain fetches resolve to the FIPS provider. The Python 3 MCP execution environment
# runs the same steps.
# Every `apk` command goes above this step: apk reads its package index through that
# provider, and fails with "cryptographic library error" once it is gone.
COPY fips/fix-openssl-cnf.sh /tmp/fix-openssl-cnf.sh
RUN sh /tmp/fix-openssl-cnf.sh /etc/ssl/openssl.cnf && rm /tmp/fix-openssl-cnf.sh

# cryptography loads OpenSSL's legacy provider on import unless this is set.
# UV_NO_BINARY_PACKAGE: no later `uv sync` (a deploy syncing its own lock at start) ever
# installs the PyPI wheel, which carries its own non-FIPS OpenSSL. start_server.sh reads
# the variable and leaves this source build in place, whatever version the lock asks for.
ENV CRYPTOGRAPHY_OPENSSL_NO_LEGACY=1 \
    UV_NO_BINARY_PACKAGE=cryptography

# Fail the build unless FIPS is really in force: the provider's self-test, FIPS mode on,
# MD5 refused for security use, and cryptography on the image's FIPS OpenSSL without
# the legacy provider.
RUN openssl-fips-test >/dev/null && \
    python -c "import _hashlib, hashlib; assert _hashlib.get_fips_mode(); hashlib.md5(usedforsecurity=False)" && \
    ! python -c "import hashlib; hashlib.md5()" 2>/dev/null && \
    python -c "from cryptography.hazmat.backends.openssl.backend import backend; assert backend._fips_enabled, 'cryptography is not on the FIPS provider'" && \
    python -c "from cryptography.hazmat.bindings._rust import openssl; assert not openssl._legacy_provider_loaded, 'legacy provider loaded'"

# FIPS 140-3 runtime guard (DataRobot's security requirement; the same files as the
# "[DataRobot] Python 3 MCP" execution environment): imported at every Python start,
# it halts the process when the crypto module fails, and with
# DATAROBOT_FIPS_ENFORCE=true also when OpenSSL is not in FIPS mode. After the checks
# above, so they don't run under it.
COPY fips/fips_guard.py fips/sitecustomize.py /etc/datarobot-fips/
ENV PYTHONPATH=/opt/code:/opt/code/mcp_core/src:/etc/datarobot-fips \
    DATAROBOT_FIPS_ENFORCE=true

# Copy the rest of the build context AFTER the deps layer so app-only changes
# never invalidate the uv sync cache. What lands here depends on the context:
#   - EE builds (context = app root): .dockerignore strips app/, mcp_core/ etc.,
#     leaving a deps-only image with start_server.sh — the platform injects the
#     model files (the app, and the MCP server code as mcp_core.zip) at runtime.
#   - Workload DockerfileProvided builds (context = the staged .build/workload
#     directory, which has no .dockerignore): this copies app/, mcp_core/src and
#     start_server.sh. Without them the container crash-loops (workload status
#     ERRORED).
COPY . .
# Compile the app and the MCP server code too, when this build has them (see above).
RUN for dir in app mcp_core/src; do \
      if [ -d "$dir" ]; then python -m compileall -q "$dir"; fi; \
    done && \
    chown -R "${UID}:${GID}" /opt/code

# DL3066 wants a numeric uid, but this user is a build arg and a variable never
# looks numeric to hadolint — acknowledged rather than hardcoding the id.
# hadolint ignore=DL3066
USER $UNAME

EXPOSE 8080

ENTRYPOINT []

# One start path for every route. start_server.sh checks the baked packages against
# the lock (nothing to install here, so no network is needed), unpacks the MCP server
# code when it arrived as an archive (custom models), and starts app.main.
CMD ["sh", "start_server.sh"]
