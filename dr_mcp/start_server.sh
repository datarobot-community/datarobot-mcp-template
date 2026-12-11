#!/bin/sh
# Copyright 2026 DataRobot, Inc. and its affiliates.
#
# All rights reserved.
# This is proprietary source code of DataRobot, Inc. and its affiliates.
#
# Released under the terms of DataRobot Tool and Utility Agreement.

# =============================================================================
# Runtime bootstrap for deployments on pinned platform EEs, i.e. whenever
# DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT is set (e.g. "[DataRobot] Python 3
# MCP"). Two surfaces run it from the model bundle:
#   - serverless custom models: the platform invokes /opt/code/start_server.sh;
#   - workloads with a generated Dockerfile: infra sets this script as the
#     container entrypoint (workload.py DEFAULT_GENERATED_ENTRYPOINT).
#
# Both sync THIS bundle's uv.lock into the venv before starting, so the bundle's pinned
# versions always win over whatever the EE image baked: the bake is only a warm cache
# that can lag. The MCP server code itself is never installed: it is source in this
# bundle (mcp_core/src) and goes on the import path below.
#
# Images built from this app's Dockerfile start through it as well (their CMD): the
# packages are baked at build time, so the sync below finds nothing to do there.
#
# It is written for deployments. Run by hand in a checkout it uses the project's own
# .venv, where it only adds what is missing and removes nothing.
#
# POSIX sh on purpose: keep it free of bashisms.
# =============================================================================

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# The project is wherever this bundle landed: /opt/code for custom models, the
# generated image's WORKDIR for workloads. Not CODE_DIR: an EE may set that at image
# level, and a workload image inherits it wherever the platform copied the bundle.
export UV_PROJECT="${SCRIPT_DIR}"
export UV_COMPILE_BYTECODE=0

# Use a cache dir under the code tree; /tmp/uv-cache is often root-owned on
# pinned platform execution environments.
export UV_CACHE_DIR="${UV_CACHE_DIR:-${SCRIPT_DIR}/.uv-cache}"
mkdir -p "${UV_CACHE_DIR}" 2>/dev/null || true

# Pick the venv, most specific first:
# 1. One built for this bundle, when an image VENV is set next to it: DataRobot's
#    generated workload build installs this bundle's lock into <bundle>/.venv, so
#    there is nothing left to install at start whatever the base image holds.
# 2. The image's own: docker EE builds bake /opt/venv, and the Python 3 MCP EE points
#    VENV_DIR at its baked venv, so the sync below only applies the delta between the
#    bake and this bundle's lock.
# 3. A project-local venv under the bundle, created here when the image has none.
VENV="${VENV_DIR:-/opt/venv}"
VENV_IS_PROJECT_LOCAL=0
if [ -f "${SCRIPT_DIR}/.venv/bin/activate" ] && [ -f "${VENV}/bin/activate" ]; then
  VENV="${SCRIPT_DIR}/.venv"
elif [ ! -f "${VENV}/bin/activate" ]; then
  VENV="${SCRIPT_DIR}/.venv"
  VENV_IS_PROJECT_LOCAL=1
fi
export UV_PROJECT_ENVIRONMENT="${VENV}"

activate_venv() {
  if [ -f "${UV_PROJECT_ENVIRONMENT}/bin/activate" ]; then
    # shellcheck disable=SC1091
    . "${UV_PROJECT_ENVIRONMENT}/bin/activate"
    return 0
  fi
  return 1
}

if ! activate_venv; then
  if command -v uv >/dev/null 2>&1; then
    uv venv "${UV_PROJECT_ENVIRONMENT}" 2>/dev/null || true
    activate_venv || true
  fi
fi

# Sync THIS bundle's lock into the venv, and require it to succeed. The baked
# environment may lag the bundle, so serving whatever the venv holds is worse than
# failing loudly here, where deployment logs (and the deploy e2e probe) show it.
# Transient failures get retries; the platform restarts the container on exit.
if ! command -v uv >/dev/null 2>&1; then
  echo "Error: uv not found on PATH; cannot sync the bundle's dependencies." >&2
  exit 1
fi
if [ ! -f "${UV_PROJECT}/pyproject.toml" ]; then
  echo "Error: no pyproject.toml under ${UV_PROJECT}; the bundle is incomplete." >&2
  exit 1
fi

# Third-party packages only. The app (--no-install-project) and the MCP server code
# (`package = false` in pyproject.toml) both run from PYTHONPATH (below), so neither is
# ever built. Building one would fetch the build backend from the package index on every
# start, which an air-gapped cluster cannot do, even when the venv already holds
# everything else the lock asks for.
# The packages this image built itself and holds: the ones named in UV_NO_BINARY_PACKAGE
# that are installed in the venv. A FIPS image builds cryptography against its own OpenSSL
# and sets that variable, so that no wheel of it, with its own OpenSSL, is ever installed.
image_built_packages() {
  for package in ${UV_NO_BINARY_PACKAGE:-}; do
    dist_name="$(printf '%s' "${package}" | tr 'A-Z.-' 'a-z__')"
    for dist_info in "${UV_PROJECT_ENVIRONMENT}"/lib/python*/site-packages/"${dist_name}"-*.dist-info; do
      if [ -d "${dist_info}" ]; then
        echo "${package}"
        break
      fi
    done
  done
}

run_uv_sync() {
  set -- --frozen --no-install-project --no-progress --color never
  # A project-local .venv is a developer's environment when this runs in a checkout:
  # keep what it has (the link to mcp_core, the dev tools). An image's venv is synced
  # exactly, so it holds what the lock says and nothing else.
  inexact="${VENV_IS_PROJECT_LOCAL}"
  # A package the image built itself stays as the image has it, whatever version the
  # lock asks for: nothing here can build another one. --inexact is what keeps it, since
  # an exact sync removes a package it is told not to install; the price is that a
  # package the image holds and the lock no longer names stays too.
  kept="$(image_built_packages)"
  if [ -n "${kept}" ]; then
    inexact=1
  fi
  if [ "${inexact}" = "1" ]; then
    set -- "$@" --inexact
  fi
  for package in ${kept}; do
    set -- "$@" --no-install-package "${package}"
  done
  if [ -f "${UV_PROJECT_ENVIRONMENT}/bin/activate" ]; then
    set -- "$@" --active
  fi
  uv sync "$@"
}

attempt=1
max_attempts=3
until run_uv_sync; do
  if [ "${attempt}" -ge "${max_attempts}" ]; then
    echo "Error: uv sync failed ${max_attempts} times; refusing to start against" >&2
    echo "whatever the venv currently holds (it may be a stale baked set)." >&2
    echo "If this cluster cannot reach a package index: this bundle's uv.lock asks for a" >&2
    echo "package or a version the image does not hold. Lock the versions the image has," >&2
    echo "or build the environment from the app's Dockerfile, then redeploy." >&2
    if [ -n "${UV_NO_BINARY_PACKAGE:-}" ]; then
      echo "If the error above is about building a package (grpcio, for one): this image takes" >&2
      echo "no ready-made wheel of ${UV_NO_BINARY_PACKAGE}, to keep their own" >&2
      echo "non-FIPS OpenSSL out, and holds no build of the one this bundle's uv.lock asks" >&2
      echo "for. A bundle that needs it cannot run on this image: build the environment" >&2
      echo "from the app's Dockerfile, then redeploy." >&2
    fi
    exit 1
  fi
  echo "uv sync failed (attempt ${attempt}/${max_attempts}); retrying in 5s..." >&2
  attempt=$((attempt + 1))
  sleep 5
done
activate_venv || true

# Optional: Dump environment variables for debugging
if [ "${ENABLE_CUSTOM_MODEL_RUNTIME_ENV_DUMP}" = "1" ]; then
    echo "Environment variables:"
    env
fi

# -----------------------------------------------------------------------------
# MCP Server
# Requires: app/ directory in the same location
#
# No --root_path / ROOT_PATH_ARG is threaded through here, unlike the dragent
# branch in the agent environments. A deployed server is served under
# https://<endpoint>/deployments/<id>/directAccess/, and drmcp already applies
# that prefix itself: MCPServerConfig reads URL_PREFIX straight from the environment
# as `mount_path` (datarobot_genai_mcp/drmcp/core/config.py) and every route is
# registered through prefix_mount_path(). Passing the prefix again would
# double-prefix it.
# -----------------------------------------------------------------------------
if [ -d "$SCRIPT_DIR/app" ]; then
    echo "Starting Custom Model environment with MCP server"

    PYTHON_BIN="python"
    if ! command -v "${PYTHON_BIN}" >/dev/null 2>&1; then
      PYTHON_BIN="python3"
    fi

    # The MCP server code is source in this bundle. A custom model holds at most 100
    # files, so that bundle carries the folder as one archive (packed at deploy time by
    # infra); image and workload builds carry the folder itself and have no archive.
    # When the archive is there it is what the bundle holds: unpack it on every start
    # (about 0.1 s) into a fresh folder that replaces the old one in one step, so an
    # interrupted or older unpack is never served. A checkout has the real folder, with
    # its pyproject.toml, and is never overwritten.
    CORE_SRC="${SCRIPT_DIR}/mcp_core/src"
    CORE_ARCHIVE="${SCRIPT_DIR}/mcp_core.zip"
    unpack_core() {
      rm -rf "$1.new" 2>/dev/null
      "${PYTHON_BIN}" -m zipfile -e "${CORE_ARCHIVE}" "$1.new" || return 1
      rm -rf "$1" && mv "$1.new" "$1"
    }
    if [ -f "${CORE_ARCHIVE}" ] && [ ! -f "${SCRIPT_DIR}/mcp_core/pyproject.toml" ]; then
      if ! unpack_core "${CORE_SRC}" 2>/dev/null; then
        # The bundle folder is read-only: unpack into a temporary folder instead.
        CORE_SRC="$(mktemp -d "${TMPDIR:-/tmp}/mcp_core.XXXXXX")/src"
        if ! unpack_core "${CORE_SRC}"; then
          echo "Error: could not unpack ${CORE_ARCHIVE}; see the message above. The archive" >&2
          echo "must be complete, and the bundle folder or the temporary folder writable." >&2
          exit 1
        fi
      fi
    fi
    if [ ! -d "${CORE_SRC}/datarobot_genai_mcp" ]; then
      echo "Error: the MCP server code is missing: no ${CORE_SRC}/datarobot_genai_mcp" >&2
      echo "and no ${CORE_ARCHIVE}. Deploy the mcp_core folder with the app." >&2
      exit 1
    fi

    # Put the bundle and the server code first on the Python path. Keep what the image
    # set: the FIPS images load their crypto guard (sitecustomize) from it.
    export PYTHONPATH="${SCRIPT_DIR}:${CORE_SRC}${PYTHONPATH:+:${PYTHONPATH}}"

    # Start the MCP server
    exec "${PYTHON_BIN}" -m app.main
fi

# -----------------------------------------------------------------------------
# Error: No valid entry point found
# -----------------------------------------------------------------------------
echo "Error: No valid entry point found in $SCRIPT_DIR"
echo "This environment requires an app/ directory containing an MCP server"
echo "exposing a runnable app.main module."
exit 1
