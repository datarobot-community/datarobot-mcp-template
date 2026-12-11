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

import os
import shutil
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pulumi
import pytest

import infra as infra_dir
from infra.dr_mcp_infra.mcp_bundle import (
    CORE_ARCHIVE_NAME,
    CORE_SOURCE_RELATIVE_PATH,
    FileBundler,
    build_core_archive,
    core_source_files,
    ensure_core_source,
    ensure_docker_build_context_files,
    normalize_shell_scripts,
    workload_ignore,
)
from infra.dr_mcp_infra.workload import (
    GENERATED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS,
    PROVIDED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS,
)


def test_ensure_docker_build_context_files_passes_when_all_present(tmp_path: Path):
    deployments_path = tmp_path / "dr_mcp"
    deployments_path.mkdir(parents=True)
    (deployments_path / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    (deployments_path / "pyproject.toml").write_text("content\n", encoding="utf-8")
    (deployments_path / "uv.lock").write_text("lock\n", encoding="utf-8")
    (deployments_path / "start_server.sh").write_text("#!/bin/sh\n", encoding="utf-8")

    ensure_docker_build_context_files(deployments_path)


def test_ensure_docker_build_context_files_raises_when_missing(tmp_path: Path):
    deployments_path = tmp_path / "dr_mcp"
    deployments_path.mkdir(parents=True)
    (deployments_path / "pyproject.toml").write_text("content\n", encoding="utf-8")

    with (
        patch.object(pulumi, "error") as mock_error,
        pytest.raises(RuntimeError, match="Dockerfile"),
    ):
        ensure_docker_build_context_files(deployments_path)

    mock_error.assert_called_once()


def _core_source(root: Path) -> Path:
    package = root / "src" / "datarobot_genai_mcp"
    (package / "drtools" / "schemas").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "py.typed").write_text("", encoding="utf-8")
    (package / "drtools" / "__init__.py").write_text("A = 1\n", encoding="utf-8")
    (package / "drtools" / "schemas" / "tool.json").write_text("{}", encoding="utf-8")
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "__init__.cpython-313.pyc").write_bytes(b"\x00")
    (package / "stale.pyc").write_bytes(b"\x00")
    return root / "src"


def test_build_core_archive_holds_the_source_and_its_data_files(tmp_path: Path):
    source = _core_source(tmp_path / "mcp_core")

    archive = build_core_archive(source, tmp_path / "out" / "mcp_core.zip")

    with zipfile.ZipFile(archive) as packed:
        assert packed.namelist() == [
            "datarobot_genai_mcp/__init__.py",
            "datarobot_genai_mcp/drtools/__init__.py",
            "datarobot_genai_mcp/drtools/schemas/tool.json",
            "datarobot_genai_mcp/py.typed",
        ]
        assert packed.read("datarobot_genai_mcp/drtools/__init__.py") == b"A = 1\n"


def test_build_core_archive_is_the_same_bytes_for_the_same_source(tmp_path: Path):
    """Pulumi tracks the file by content: an unchanged source must not look changed."""
    source = _core_source(tmp_path / "mcp_core")
    first = build_core_archive(source, tmp_path / "a" / "mcp_core.zip").read_bytes()
    for path in source.rglob("*.py"):
        os.utime(path, (1_700_000_000, 1_700_000_000))

    second = build_core_archive(source, tmp_path / "b" / "mcp_core.zip").read_bytes()

    assert first == second


def test_build_core_archive_does_not_depend_on_the_machine(tmp_path: Path):
    """Stored, not compressed, and marked the same on every system."""
    source = _core_source(tmp_path / "mcp_core")

    archive = build_core_archive(source, tmp_path / "mcp_core.zip")

    with zipfile.ZipFile(archive) as packed:
        assert {entry.compress_type for entry in packed.infolist()} == {
            zipfile.ZIP_STORED
        }
        assert {entry.create_system for entry in packed.infolist()} == {3}


def test_build_core_archive_leaves_an_unchanged_archive_alone(tmp_path: Path):
    source = _core_source(tmp_path / "mcp_core")
    archive = build_core_archive(source, tmp_path / "out" / "mcp_core.zip")
    os.utime(archive, ns=(1_000_000_000, 1_000_000_000))

    build_core_archive(source, archive)

    assert archive.stat().st_mtime_ns == 1_000_000_000
    assert [path.name for path in archive.parent.iterdir()] == ["mcp_core.zip"]


def test_build_core_archive_replaces_a_changed_archive(tmp_path: Path):
    source = _core_source(tmp_path / "mcp_core")
    archive = build_core_archive(source, tmp_path / "out" / "mcp_core.zip")
    (source / "datarobot_genai_mcp" / "new_module.py").write_text("B = 2\n")

    build_core_archive(source, archive)

    with zipfile.ZipFile(archive) as packed:
        assert "datarobot_genai_mcp/new_module.py" in packed.namelist()
    assert [path.name for path in archive.parent.iterdir()] == ["mcp_core.zip"]


def test_ensure_core_source_returns_the_folder(tmp_path: Path):
    source = _core_source(tmp_path / "dr_mcp" / "mcp_core")

    assert ensure_core_source(tmp_path / "dr_mcp") == source


def test_ensure_core_source_stops_when_the_code_is_missing(tmp_path: Path):
    (tmp_path / "dr_mcp" / "mcp_core").mkdir(parents=True)

    with (
        patch.object(pulumi, "error") as mock_error,
        pytest.raises(RuntimeError, match="Restore the mcp_core folder"),
    ):
        ensure_core_source(tmp_path / "dr_mcp")

    mock_error.assert_called_once()


def _staged(app: Path, target: Path, patterns: tuple[str, ...]) -> set[str]:
    shutil.copytree(app, target, ignore=workload_ignore(app, patterns))
    return {
        path.relative_to(target).as_posix()
        for path in target.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize(
    "patterns",
    [
        PROVIDED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS,
        GENERATED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS,
    ],
)
def test_workload_staging_keeps_the_server_code_whole(tmp_path: Path, patterns):
    """A name pattern meant for the top of the app must not reach into the source."""
    app = tmp_path / "dr_mcp"
    package = app / "mcp_core" / "src" / "datarobot_genai_mcp"
    for kept in (
        "__init__.py",
        "drmcp/test_utils/test_interactive.py",
        "drtools/tests/helpers.py",
        "drtools/pytest.ini",
        "py.typed",
    ):
        (package / kept).parent.mkdir(parents=True, exist_ok=True)
        (package / kept).write_text("", encoding="utf-8")
    for dropped in (
        "test_interactive.py",
        "tests/test_app.py",
        ".coverage",
        "coverage.xml",
        "htmlcov/index.html",
        "mcp_core/pyproject.toml",
        "mcp_core/README.md",
        "mcp_core/tests/test_core.py",
        "mcp_core/docs/guide.md",
        "mcp_core/.coverage",
        "mcp_core/src/datarobot_genai_mcp/__pycache__/x.cpython-313.pyc",
    ):
        (app / dropped).parent.mkdir(parents=True, exist_ok=True)
        (app / dropped).write_text("", encoding="utf-8")
    (app / "app").mkdir()
    (app / "app" / "main.py").write_text("", encoding="utf-8")
    (app / "start_server.sh").write_text("", encoding="utf-8")

    staged = _staged(app, tmp_path / "staged", patterns)

    source = "mcp_core/src/datarobot_genai_mcp"
    assert staged == {
        "app/main.py",
        "start_server.sh",
        f"{source}/__init__.py",
        f"{source}/drmcp/test_utils/test_interactive.py",
        f"{source}/drtools/tests/helpers.py",
        f"{source}/drtools/pytest.ini",
        f"{source}/py.typed",
    }


REPOSITORY = Path(__file__).resolve().parents[5]
REAL_APP = REPOSITORY / "dr_mcp"


def test_a_workload_and_a_custom_model_carry_the_same_server_code(tmp_path: Path):
    """The staged folder (workload) and the archive (custom model), from the real app."""
    source = REAL_APP / CORE_SOURCE_RELATIVE_PATH
    staged = _staged(
        REAL_APP, tmp_path / "staged", GENERATED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS
    )
    prefix = f"{CORE_SOURCE_RELATIVE_PATH}/"

    in_the_workload = {
        name[len(prefix) :] for name in staged if name.startswith(prefix)
    }
    with zipfile.ZipFile(build_core_archive(source, tmp_path / "core.zip")) as packed:
        in_the_custom_model = set(packed.namelist())

    assert in_the_workload == in_the_custom_model
    assert len(in_the_custom_model) == len(core_source_files(source)) > 100
    # Of mcp_core, only src is staged.
    assert {name.split("/")[1] for name in staged if name.startswith("mcp_core/")} == {
        "src"
    }


def _fake_bundle(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A custom-model bundle with the real start script, and what to run it with.

    `uv` is replaced by a stub that does nothing, so the test needs no network and no
    package index; `python` is the interpreter running the tests.
    """
    package = tmp_path / "source" / "datarobot_genai_mcp"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("WHO = 'from the archive'\n", encoding="utf-8")
    bundle = tmp_path / "bundle"
    (bundle / "app").mkdir(parents=True)
    (bundle / "app" / "__init__.py").write_text("", encoding="utf-8")
    (bundle / "app" / "main.py").write_text(
        "import datarobot_genai_mcp\n"
        "print('CODE', datarobot_genai_mcp.WHO, datarobot_genai_mcp.__file__)\n",
        encoding="utf-8",
    )
    (bundle / "pyproject.toml").write_text("", encoding="utf-8")
    shutil.copy(REAL_APP / "start_server.sh", bundle / "start_server.sh")
    build_core_archive(tmp_path / "source", bundle / CORE_ARCHIVE_NAME)

    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "uv").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (tools / "uv").chmod(0o755)
    (tools / "python").symlink_to(sys.executable)
    environment = {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path / "tmp"),
        "VENV_DIR": str(tmp_path / "no-such-venv"),
    }
    (tmp_path / "tmp").mkdir()
    return bundle, environment


def _start(bundle: Path, environment: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(bundle / "start_server.sh")],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )


posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="start_server.sh runs in a Linux container"
)
# Root ignores file permissions, so a bundle cannot be made read-only for it.
not_as_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root can write to a read-only folder",
)


@posix_only
def test_the_start_script_unpacks_the_archive_this_module_builds(tmp_path: Path):
    """The archive's name and layout are written once here and once in the script."""
    bundle, environment = _fake_bundle(tmp_path)

    result = _start(bundle, environment)

    assert result.returncode == 0, result.stderr
    unpacked = bundle / "mcp_core" / "src" / "datarobot_genai_mcp" / "__init__.py"
    assert f"CODE from the archive {unpacked}" in result.stdout


@posix_only
def test_the_start_script_replaces_an_older_or_partial_unpack(tmp_path: Path):
    bundle, environment = _fake_bundle(tmp_path)
    stale = bundle / "mcp_core" / "src" / "datarobot_genai_mcp"
    stale.mkdir(parents=True)
    (stale / "__init__.py").write_text("WHO = 'stale'\n", encoding="utf-8")
    (stale / "left_over.py").write_text("", encoding="utf-8")

    result = _start(bundle, environment)

    assert result.returncode == 0, result.stderr
    assert "CODE from the archive" in result.stdout
    assert not (stale / "left_over.py").exists()


@posix_only
@not_as_root
def test_the_start_script_works_from_a_read_only_bundle(tmp_path: Path):
    bundle, environment = _fake_bundle(tmp_path)
    bundle.chmod(0o555)
    try:
        result = _start(bundle, environment)
    finally:
        bundle.chmod(0o755)

    assert result.returncode == 0, result.stderr
    assert "CODE from the archive" in result.stdout
    assert not (bundle / "mcp_core").exists()
    assert str(tmp_path / "tmp") in result.stdout


@posix_only
def test_the_start_script_never_overwrites_a_checkout(tmp_path: Path):
    """A folder with its pyproject.toml is the real source, not an unpack."""
    bundle, environment = _fake_bundle(tmp_path)
    package = bundle / "mcp_core" / "src" / "datarobot_genai_mcp"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("WHO = 'from the folder'\n", encoding="utf-8")
    (bundle / "mcp_core" / "pyproject.toml").write_text("", encoding="utf-8")

    result = _start(bundle, environment)

    assert result.returncode == 0, result.stderr
    assert "CODE from the folder" in result.stdout


@posix_only
def test_the_start_script_says_when_the_code_is_missing(tmp_path: Path):
    bundle, environment = _fake_bundle(tmp_path)
    (bundle / CORE_ARCHIVE_NAME).unlink()

    result = _start(bundle, environment)

    assert result.returncode == 1
    assert "the MCP server code is missing" in result.stderr


def test_build_core_archive_refuses_an_empty_source(tmp_path: Path):
    empty = tmp_path / "mcp_core" / "src"
    empty.mkdir(parents=True)

    with (
        patch.object(pulumi, "error") as mock_error,
        pytest.raises(RuntimeError, match="Restore the mcp_core folder"),
    ):
        build_core_archive(empty, tmp_path / "mcp_core.zip")

    mock_error.assert_called_once()


def test_normalize_shell_scripts_rewrites_crlf_to_lf(tmp_path: Path):
    script = tmp_path / "start_server.sh"
    script.write_bytes(b"if [ 1 ]; then\r\n  echo hi\r\nfi\r\n")
    bundle = [(str(script), "start_server.sh")]

    assert normalize_shell_scripts(bundle) == bundle

    assert script.read_bytes() == b"if [ 1 ]; then\n  echo hi\nfi\n"


def test_normalize_shell_scripts_leaves_other_files_alone(tmp_path: Path):
    module = tmp_path / "main.py"
    module.write_bytes(b"x = 1\r\n")

    normalize_shell_scripts([(str(module), "app/main.py")])

    assert module.read_bytes() == b"x = 1\r\n"


@contextmanager
def env(**variables: str | None):
    """Temporarily set or remove environment variables."""
    originals = {name: os.environ.get(name) for name in variables}
    try:
        for name, value in variables.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        yield
    finally:
        for name, original in originals.items():
            if original is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = original


class TestFileBundler:
    @pytest.fixture
    def project_dir(self):
        yield infra_dir.project_dir.parent

    @pytest.fixture
    def deployment_app_path(self, project_dir):
        yield project_dir / "dr_mcp"

    def test_setup_build_dir_for_workload_artifact_source_dir_return(self, tmp_path):
        ignore_patterns = ["file.py"]
        source_dir = tmp_path / "src"
        source_dir.mkdir()
        dockerfile_rel_path = "Dockerfile"
        dockerfile = source_dir / dockerfile_rel_path
        dockerfile.write_text("hi")
        build_dir = tmp_path / ".build"
        file_bundler = FileBundler(source_dir, project_dir_abs_path=tmp_path)

        actual = file_bundler.setup_build_dir_for_workload_artifact_source_dir(
            build_dir, ignore_patterns
        )

        expected = build_dir
        assert actual == expected
        assert build_dir.exists()

    def test_setup_build_dir_for_workload_artifact_source_dir__for_provided_dockerfile(
        self, tmp_path, deployment_app_path, project_dir
    ):
        file_bundler = FileBundler(deployment_app_path, project_dir)
        ignore_patterns = PROVIDED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS
        build_dir = tmp_path / ".build"

        file_bundler.setup_build_dir_for_workload_artifact_source_dir(
            build_dir, ignore_patterns
        )

        assert build_dir.exists()
        assert (build_dir / "app").exists()
        assert (build_dir / "start_server.sh").exists()
        assert (build_dir / "pyproject.toml").exists()
        assert (build_dir / "Dockerfile").exists()
        # no check for uv.lock because the base mcp template doesn't have one
        assert not (build_dir / ".dockerignore").exists()

    def test_setup_build_dir_for_workload_artifact_source_dir__for_generated_dockerfile(
        self, tmp_path, deployment_app_path, project_dir
    ):
        file_bundler = FileBundler(deployment_app_path, project_dir)
        build_dir = tmp_path
        ignore_patterns = GENERATED_DOCKERFILE_BUILD_DIR_IGNORE_PATTERNS

        file_bundler.setup_build_dir_for_workload_artifact_source_dir(
            build_dir, ignore_patterns
        )

        assert build_dir.exists()
        assert (build_dir / "app").exists()
        assert (build_dir / "start_server.sh").exists()
        assert (build_dir / "pyproject.toml").exists()
        # no check for uv.lock because the base mcp template doesn't have one
        assert not (build_dir / "Dockerfile").exists()
        assert not (build_dir / ".dockerignore").exists()

    @pytest.mark.parametrize("value", ["none", "false", "0", "NONE"])
    def test_resolve_dockerfile_relative_path__disabled_values_return_none(
        self, value: str, tmp_path
    ):
        with env(MCP_WORKLOAD_DOCKERFILE_PATH=value):
            actual = FileBundler.resolve_dockerfile_relative_path(tmp_path)

            expected = None
            assert actual == expected

    def test_resolve_dockerfile_relative_path__explicit_dockerfile_path(self, tmp_path):
        with env(MCP_WORKLOAD_DOCKERFILE_PATH="custom/Dockerfile"):
            actual = FileBundler.resolve_dockerfile_relative_path(tmp_path)

            expected = "custom/Dockerfile"
            assert actual == expected

    def test_resolve_dockerfile_relative_path__when_dockerfile_missing(self, tmp_path):
        project_dir = tmp_path / "infra" / "infra"
        with (
            env(MCP_WORKLOAD_DOCKERFILE_PATH=None),
        ):
            actual = FileBundler.resolve_dockerfile_relative_path(project_dir)

            expected = None
            assert actual == expected

    def test_resolve_dockerfile_relative_path__returns_default_dockerfile(
        self, tmp_path
    ):
        mcp_dir = tmp_path / "infra" / "dr_mcp"
        mcp_dir.mkdir(parents=True)
        (mcp_dir / "Dockerfile").write_text("FROM scratch\n")
        with (
            env(MCP_WORKLOAD_DOCKERFILE_PATH=None),
        ):
            actual = FileBundler.resolve_dockerfile_relative_path(mcp_dir)

            expected = "Dockerfile"
            assert actual == expected
