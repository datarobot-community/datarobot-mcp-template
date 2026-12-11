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

"""Source bundle helpers for workload image builds."""

from __future__ import annotations

import io
import os
import shutil
import string
import zipfile
from collections.abc import Callable
from pathlib import Path

import pulumi

DOCKERFILE_RELATIVE_PATH = "Dockerfile"
PYPROJECT_RELATIVE_PATH = "pyproject.toml"
UV_LOCK_RELATIVE_PATH = "uv.lock"
START_SERVER_RELATIVE_PATH = "start_server.sh"
DOCKER_BUILD_CONTEXT_FILES = (
    DOCKERFILE_RELATIVE_PATH,
    PYPROJECT_RELATIVE_PATH,
    UV_LOCK_RELATIVE_PATH,
    START_SERVER_RELATIVE_PATH,
)

CRLF = b"\r\n"
LF = b"\n"

# The MCP server code, plain source inside the app folder.
CORE_FOLDER = "mcp_core"
CORE_SOURCE_RELATIVE_PATH = f"{CORE_FOLDER}/src"
CORE_PACKAGE_RELATIVE_PATH = f"{CORE_SOURCE_RELATIVE_PATH}/datarobot_genai_mcp"
# Its name in a custom model bundle; start_server.sh unpacks it by this name.
CORE_ARCHIVE_NAME = "mcp_core.zip"
# A custom model version takes at most this many files (the platform's default; a
# cluster can be configured differently).
CUSTOM_MODEL_FILE_LIMIT = 100
# The same bytes for the same source, on every machine, so Pulumi sees no change: one
# fixed date (1980 is the earliest the zip format holds), one file mode, entries stored
# without compression (compressed bytes depend on the zlib build), and one "created on"
# value (Python writes a different one on Windows).
_CORE_ARCHIVE_ENTRY_DATE = (1980, 1, 1, 0, 0, 0)
_CORE_ARCHIVE_ENTRY_MODE = 0o644
_CORE_ARCHIVE_CREATED_ON_UNIX = 3
_CORE_ARCHIVE_SKIPPED_DIRS = frozenset({"__pycache__"})
_CORE_ARCHIVE_SKIPPED_SUFFIXES = frozenset({".pyc", ".pyo"})
_CACHES_ONLY = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")


def ensure_docker_build_context_files(deployments_path: Path) -> None:
    """Verify Docker build files exist at the app root.

    Custom execution-environment builds and workload DockerfileProvided builds
    both use the app root as context. Source files live here permanently —
    nothing is mirrored into a ``docker/`` subdirectory.
    """
    missing = [
        relative_path
        for relative_path in DOCKER_BUILD_CONTEXT_FILES
        if not (deployments_path / relative_path).is_file()
    ]
    if missing:
        message = f"Docker build requires {', '.join(missing)} under {deployments_path}"
        pulumi.error(message)
        raise RuntimeError(message)


def normalize_shell_scripts(
    source_files: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Rewrite bundled ``*.sh`` files to LF line endings and return the bundle.

    These run under ``/bin/sh`` in a Linux container, where a trailing CR sticks
    to the last token of every line -- ``then<CR>`` stops being the ``then``
    keyword and the parser runs off the end of the file. Windows checkouts can
    leave CRLF on disk and the bundle is uploaded byte for byte, so normalize
    here, the last point we control. Idempotent, and rewriting in place keeps
    the paths Pulumi tracks stable.
    """
    for abs_path, rel_path in source_files:
        if not rel_path.endswith(".sh"):
            continue
        path = Path(abs_path)
        content = path.read_bytes()
        if CRLF not in content:
            continue
        path.write_bytes(content.replace(CRLF, LF))
        pulumi.info(f"Normalized CRLF line endings to LF in {rel_path}")
    return source_files


def core_source_files(source_dir: Path) -> list[Path]:
    """Every file of the MCP server source that a deployment needs, in a fixed order."""
    return sorted(
        path
        for path in source_dir.rglob("*")
        if path.is_file()
        and path.suffix not in _CORE_ARCHIVE_SKIPPED_SUFFIXES
        and not _CORE_ARCHIVE_SKIPPED_DIRS.intersection(
            path.relative_to(source_dir).parts
        )
    )


def ensure_core_source(deployments_path: Path) -> Path:
    """Return the MCP server source folder, or stop the deploy when it is not there.

    The start script and the Dockerfile both need it, so a deployment without it can
    only fail later, at container start, where the cause is harder to see.
    """
    source_dir = deployments_path / CORE_SOURCE_RELATIVE_PATH
    if not (deployments_path / CORE_PACKAGE_RELATIVE_PATH).is_dir():
        message = (
            f"No MCP server source under {source_dir}. Restore the {CORE_FOLDER} "
            "folder from the template before deploying."
        )
        pulumi.error(message)
        raise RuntimeError(message)
    return source_dir


def build_core_archive(source_dir: Path, archive_path: Path) -> Path:
    """Pack the MCP server source into one file for a custom model bundle.

    A custom model version holds at most 100 files and this source is about 200, so
    that bundle carries it as one archive, which start_server.sh unpacks before it
    starts the server. The archive is rebuilt on every deploy and never committed;
    image and workload builds copy the folder as it is.
    """
    files = core_source_files(source_dir)
    if not files:
        message = (
            f"No MCP server source under {source_dir}. Restore the {CORE_FOLDER} "
            "folder from the template before deploying."
        )
        pulumi.error(message)
        raise RuntimeError(message)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for path in files:
            entry = zipfile.ZipInfo(
                path.relative_to(source_dir).as_posix(), _CORE_ARCHIVE_ENTRY_DATE
            )
            entry.compress_type = zipfile.ZIP_STORED
            entry.create_system = _CORE_ARCHIVE_CREATED_ON_UNIX
            entry.external_attr = _CORE_ARCHIVE_ENTRY_MODE << 16
            archive.writestr(entry, path.read_bytes())
    data = buffer.getvalue()

    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_path.is_file() and archive_path.read_bytes() == data:
        return archive_path
    # Written beside the target and moved into place, so another run that reads the
    # archive at this moment never sees half of it.
    temporary = archive_path.with_name(f"{archive_path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.replace(temporary, archive_path)
    return archive_path


def workload_ignore(
    deployments_path: Path, patterns: tuple[str, ...]
) -> Callable[[str, list[str]], set[str]]:
    """Which names are left out when the app folder is staged for a workload build.

    The patterns name files at the top of the app, but shutil matches a name at every
    depth. The MCP server code has to reach the image complete, so below mcp_core/src
    only caches are left out, and of mcp_core itself only src is staged: its tests,
    docs and project file are not needed to run.
    """
    by_name = shutil.ignore_patterns(*patterns)
    core = deployments_path / CORE_FOLDER
    core_source = deployments_path / CORE_SOURCE_RELATIVE_PATH

    def ignore(directory: str, names: list[str]) -> set[str]:
        current = Path(directory)
        if current == core:
            return {name for name in names if name != "src"}
        if current == core_source or core_source in current.parents:
            return set(_CACHES_ONLY(directory, names))
        return set(by_name(directory, names))

    return ignore


class FileBundler:
    def __init__(self, deployment_app_abs_path: Path, project_dir_abs_path: Path):
        self.deployment_app_abs_path = deployment_app_abs_path
        self.project_dir_abs_path = project_dir_abs_path
        self._safe_dir_name_chars = set(string.ascii_letters + string.digits + "_.-")

    @classmethod
    def resolve_dockerfile_relative_path(
        cls, deployment_app_abs_path: Path
    ) -> str | None:
        """
        Return a Dockerfile path relative to the app directory when using DockerfileProvided.

        ``MCP_WORKLOAD_DOCKERFILE_PATH`` overrides the default ``Dockerfile``
        check. Set ``MCP_WORKLOAD_DOCKERFILE_PATH=none`` (or ``false``/``0``) to force
        generated mode.
        """
        explicit = os.getenv("MCP_WORKLOAD_DOCKERFILE_PATH", "").strip()
        if explicit.lower() in {"none", "false", "0"}:
            return None
        if explicit:
            return explicit

        DEFAULT_DOCKERFILE_RELATIVE_PATH = "Dockerfile"
        default_path = deployment_app_abs_path / DEFAULT_DOCKERFILE_RELATIVE_PATH
        if default_path.is_file():
            return DEFAULT_DOCKERFILE_RELATIVE_PATH
        return None

    def _safe_dir_name(self, dir_name: str) -> str:
        return "".join(
            ch if ch in self._safe_dir_name_chars else "-" for ch in dir_name
        )

    def get_workload_build_dir_abs_path(
        self, build_dir_relative_path: Path | str, mcp_server_asset_name: str
    ) -> Path:
        build_dir_abs_path = (
            self.project_dir_abs_path
            / build_dir_relative_path
            / self._safe_dir_name(mcp_server_asset_name)
        )
        return build_dir_abs_path

    def setup_build_dir_for_workload_artifact_source_dir(
        self, build_dir_abs_path: Path, ignore_patterns: tuple[str, ...]
    ) -> Path:
        if build_dir_abs_path.exists():
            shutil.rmtree(build_dir_abs_path)

        shutil.copytree(
            self.deployment_app_abs_path,
            build_dir_abs_path,
            ignore=workload_ignore(self.deployment_app_abs_path, ignore_patterns),
        )

        return build_dir_abs_path
