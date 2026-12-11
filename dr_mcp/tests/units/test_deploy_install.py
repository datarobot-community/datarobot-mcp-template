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
"""A deployment's install step and start script, run for real against stand-ins."""

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[2]
# What the Workload API's generated Dockerfile runs, right after it copies only
# pyproject.toml and uv.lock into an empty folder.
PLATFORM_INSTALL_STEP = [
    "uv",
    "sync",
    "--frozen",
    "--no-dev",
    "--no-install-project",
    "--dry-run",
]
UV_SETTINGS_FROM_THIS_RUN = (
    "VIRTUAL_ENV",
    "UV_PROJECT",
    "UV_PROJECT_ENVIRONMENT",
    "PYTHONPATH",
)


def _write_executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not on PATH")
def test_platform_install_step_needs_only_the_project_and_lock_files(
    tmp_path: Path,
) -> None:
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copy(APP_DIR / name, tmp_path / name)
    env = {k: v for k, v in os.environ.items() if k not in UV_SETTINGS_FROM_THIS_RUN}

    result = subprocess.run(
        PLATFORM_INSTALL_STEP, cwd=tmp_path, env=env, capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr


def test_dockerfile_installs_system_packages_before_the_fips_step() -> None:
    """`apk` cannot read its package index once the FIPS step has removed OpenSSL's
    legacy provider, so an `apk` command after that step fails the image build."""
    dockerfile = APP_DIR / "Dockerfile"
    if not dockerfile.is_file():
        pytest.skip("this project has no Dockerfile")
    lines = dockerfile.read_text().splitlines()
    fips_steps = [
        number
        for number, line in enumerate(lines)
        if line.startswith("RUN") and "fix-openssl-cnf.sh" in line
    ]
    if not fips_steps:
        pytest.skip("this Dockerfile has no FIPS config step")

    apk_after = [
        f"line {number + 1}: {line.strip()}"
        for number, line in enumerate(lines)
        if number > fips_steps[0]
        and not line.lstrip().startswith("#")
        and re.search(r"\bapk\s+(add|del|update|upgrade|fix)\b", line)
    ]

    assert not apk_after, (
        "Move these above the fix-openssl-cnf.sh step in the Dockerfile: "
        + "; ".join(apk_after)
    )


class TestStartScriptPicksTheVenv:
    """start_server.sh, with uv and python replaced by scripts that record their call."""

    @pytest.fixture
    def bundle(self, tmp_path: Path) -> Path:
        bundle = tmp_path / "bundle"
        (bundle / "app").mkdir(parents=True)
        (bundle / "mcp_core" / "src" / "datarobot_genai_mcp").mkdir(parents=True)
        (bundle / "mcp_core" / "pyproject.toml").write_text("")
        (bundle / "pyproject.toml").write_text("")
        shutil.copy(APP_DIR / "start_server.sh", bundle / "start_server.sh")
        record = tmp_path / "calls.txt"
        _write_executable(
            tmp_path / "bin" / "uv",
            f'echo "uv venv=$UV_PROJECT_ENVIRONMENT args=$*" >> {record}\n',
        )
        _write_executable(
            tmp_path / "bin" / "python",
            f'echo "python venv=$PICKED_VENV" >> {record}\n',
        )
        # The venv an execution environment image ships, named by VENV_DIR.
        _write_executable(
            tmp_path / "image-venv" / "bin" / "activate", "export PICKED_VENV=image\n"
        )
        return bundle

    def _start(self, bundle: Path, **settings: str) -> list[str]:
        root = bundle.parent
        env = {
            "PATH": f"{root / 'bin'}:/usr/bin:/bin",
            "VENV_DIR": str(root / "image-venv"),
            "HOME": str(root),
            **settings,
        }
        subprocess.run(
            ["sh", "start_server.sh"], cwd=bundle, env=env, check=True, timeout=30
        )
        return (root / "calls.txt").read_text().splitlines()

    def test_uses_the_image_venv_when_the_bundle_has_none(self, bundle: Path) -> None:
        calls = self._start(bundle)

        actual = calls[-1]
        expected = "python venv=image"
        assert actual == expected

    def test_uses_the_venv_built_for_this_bundle_when_there_is_one(
        self, bundle: Path
    ) -> None:
        # The Workload API's generated build installs the bundle's lock into <bundle>/.venv.
        _write_executable(
            bundle / ".venv" / "bin" / "activate", "export PICKED_VENV=bundle\n"
        )

        calls = self._start(bundle)

        actual = (calls[0].split(" args=")[0], calls[-1])
        expected = (f"uv venv={bundle / '.venv'}", "python venv=bundle")
        assert actual == expected

    def test_installs_third_party_packages_only(self, bundle: Path) -> None:
        calls = self._start(bundle)

        actual = calls[0].split(" args=")[1]
        expected = (
            "sync --frozen --no-install-project --no-progress --color never --active"
        )
        assert actual == expected

    def test_keeps_the_packages_the_image_built_itself(self, bundle: Path) -> None:
        # GIVEN a FIPS image: it built cryptography itself and takes no wheel of it or of grpcio
        site_packages = (
            bundle.parent / "image-venv" / "lib" / "python3.15" / "site-packages"
        )
        (site_packages / "cryptography-50.0.2.dist-info").mkdir(parents=True)

        # WHEN a bundle starts on it
        calls = self._start(bundle, UV_NO_BINARY_PACKAGE="cryptography grpcio")

        # THEN the sync leaves the image's cryptography alone, whatever the lock asks for,
        # and is not told to skip grpcio, which the image does not hold
        actual = calls[0].split(" args=")[1]
        expected = (
            "sync --frozen --no-install-project --no-progress --color never"
            " --inexact --no-install-package cryptography --active"
        )
        assert actual == expected

    def test_an_image_that_holds_none_of_them_is_synced_exactly(
        self, bundle: Path
    ) -> None:
        calls = self._start(bundle, UV_NO_BINARY_PACKAGE="cryptography grpcio")

        actual = calls[0].split(" args=")[1]
        expected = (
            "sync --frozen --no-install-project --no-progress --color never --active"
        )
        assert actual == expected
