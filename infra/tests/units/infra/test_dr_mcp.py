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
import sys
import zipfile
from collections import namedtuple
from pathlib import Path
from typing import cast
from unittest.mock import MagicMock, Mock, PropertyMock, patch

import datarobot as dr
import pytest
from datarobot.enums import EXECUTION_ENVIRONMENT_VERSION_BUILD_STATUS
from datarobot.errors import ClientError
from datarobot_pulumi_utils.schema.exec_envs import RuntimeEnvironment

import infra.dr_mcp_infra.mcp_execution_environment as mcp_ee
from dev_tools.lineage.pulumi_managers import (
    MCPPromptMetadataPulumiManager,
    MCPResourceMetadataPulumiManager,
    MCPToolMetadataPulumiManager,
)

# Ensure the units test directory is in sys.path for proper imports
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


# Patch all Pulumi resources and functions used in the module
@pytest.fixture(autouse=True)
def pulumi_mocks(monkeypatch, tmp_path):
    monkeypatch.setenv("PULUMI_STACK_CONTEXT", "unittest")
    # These tests exercise datarobot-serverless provisioning; override host .env.
    monkeypatch.setenv("ENABLE_MCP_ON_WORKLOAD_API", "false")
    monkeypatch.delenv("DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", raising=False)
    monkeypatch.delenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID", raising=False
    )
    monkeypatch.delenv("DATAROBOT_DEFAULT_PREDICTION_ENVIRONMENT", raising=False)
    monkeypatch.setattr("datarobot_pulumi_utils.pulumi.export", MagicMock())
    # Mock infra.__init__ exported objects
    mock_use_case = MagicMock()
    mock_use_case.id = "mock-use-case-id"
    mock_project_dir = tmp_path
    monkeypatch.setattr("infra.use_case", mock_use_case)
    monkeypatch.setattr("infra.project_dir", mock_project_dir)

    # Create the mcp app directory structure expected by module-level code.
    # mcp_execution_environment binds project_dir at its own import, so patch the
    # submodule's global too — otherwise the docker-context check (and the tests'
    # stub files) would run against the real rendered app directory.
    monkeypatch.setattr(
        "infra.dr_mcp_infra.mcp_execution_environment.project_dir",
        mock_project_dir,
    )
    mcp_app_dir = tmp_path.parent / "dr_mcp"
    mcp_app_dir.mkdir(exist_ok=True)
    docker_build_files = {
        "Dockerfile": "FROM scratch\n",
        "pyproject.toml": "",
        "uv.lock": "",
        "start_server.sh": "#!/bin/sh\n",
    }
    for filename, content in docker_build_files.items():
        (mcp_app_dir / filename).write_text(content, encoding="utf-8")
    # The MCP server code: a deploy stops without it.
    core_package = mcp_app_dir / "mcp_core" / "src" / "datarobot_genai_mcp"
    core_package.mkdir(parents=True, exist_ok=True)
    (core_package / "__init__.py").write_text("", encoding="utf-8")

    # Mock user params module
    mock_user_params_module = MagicMock()
    mock_user_params_module.MCP_USER_RUNTIME_PARAMETERS = []
    monkeypatch.setitem(
        sys.modules,
        "infra.dr_mcp_user_params",
        mock_user_params_module,
    )

    # Mock pulumi_datarobot resources
    monkeypatch.setattr("pulumi_datarobot.ExecutionEnvironment", MagicMock())
    monkeypatch.setattr("pulumi_datarobot.CustomModel", MagicMock())
    monkeypatch.setattr("pulumi_datarobot.RegisteredModel", MagicMock())
    monkeypatch.setattr("pulumi_datarobot.PredictionEnvironment", MagicMock())
    monkeypatch.setattr("pulumi_datarobot.Deployment", MagicMock())
    monkeypatch.setattr("pulumi_datarobot.ApiTokenCredential", MagicMock())
    monkeypatch.setattr("pulumi_datarobot.ApiTokenCredentialArgs", MagicMock())

    # Mock CustomModelRuntimeParameterValueArgs to return simple namedtuple objects
    RuntimeParam = namedtuple(
        "RuntimeParam", ["key", "type", "value"], defaults=[None, None, None]
    )
    monkeypatch.setattr(
        "pulumi_datarobot.CustomModelRuntimeParameterValueArgs", RuntimeParam
    )
    monkeypatch.setattr("pulumi_datarobot.CustomModelTagArgs", MagicMock())

    # Patch the id property shared by every RuntimeEnvironment instance
    from datarobot_pulumi_utils.schema.exec_envs import RuntimeEnvironment

    patcher = patch.object(
        RuntimeEnvironment,
        "id",
        new_callable=PropertyMock,
        return_value="python-3-mcp-id",
    )
    patcher.start()

    # Mock pulumi functions
    monkeypatch.setattr("pulumi.export", MagicMock())
    monkeypatch.setattr("pulumi.info", MagicMock())
    monkeypatch.setattr("pulumi.warn", MagicMock())
    monkeypatch.setattr("pulumi.log.error", MagicMock())

    # Mock datarobot.ExecutionEnvironmentVersion.get to return a successful version by default
    from datarobot.enums import EXECUTION_ENVIRONMENT_VERSION_BUILD_STATUS

    _default_ee_version = MagicMock()
    _default_ee_version.id = "690cd2f698419673f938f7c4"
    _default_ee_version.build_status = (
        EXECUTION_ENVIRONMENT_VERSION_BUILD_STATUS.SUCCESS
    )
    monkeypatch.setattr(
        "datarobot.ExecutionEnvironmentVersion.get",
        MagicMock(return_value=_default_ee_version),
    )

    # Mock Output to behave like a Pulumi Output with .apply() / .secret().
    # Use __init__ (not __new__) so MagicMock finishes setup before setattr;
    # otherwise SESSION_SECRET_KEY → Output.secret() raises AttributeError: _mock_methods.
    class MockOutput(MagicMock):
        def __init__(self, val=None, *args, **kwargs):
            # Do not pass val to MagicMock — it would be treated as `spec`.
            super().__init__(*args, **kwargs)
            self.apply = MagicMock(side_effect=lambda fn, v=val: fn(v))

        @classmethod
        def __class_getitem__(cls, item):
            return cls

        @classmethod
        def secret(cls, val):
            return cls(val)

    MockOutput.from_input = MagicMock(side_effect=lambda val: MockOutput(val))
    MockOutput.format = MagicMock()
    monkeypatch.setattr("pulumi.Output", MockOutput)

    # Mock MCP metadata related module
    monkeypatch.setattr(MCPToolMetadataPulumiManager, "load_metadata", Mock())
    monkeypatch.setattr(MCPToolMetadataPulumiManager, "create_pulumi_resources", Mock())
    monkeypatch.setattr(
        MCPToolMetadataPulumiManager, "export_summary_to_pulumi_stack", Mock()
    )
    monkeypatch.setattr(MCPPromptMetadataPulumiManager, "load_metadata", Mock())
    monkeypatch.setattr(
        MCPPromptMetadataPulumiManager, "create_pulumi_resources", Mock()
    )
    monkeypatch.setattr(
        MCPPromptMetadataPulumiManager, "export_summary_to_pulumi_stack", Mock()
    )
    monkeypatch.setattr(MCPResourceMetadataPulumiManager, "load_metadata", Mock())
    monkeypatch.setattr(
        MCPResourceMetadataPulumiManager, "create_pulumi_resources", Mock()
    )
    monkeypatch.setattr(
        MCPResourceMetadataPulumiManager, "export_summary_to_pulumi_stack", Mock()
    )

    yield
    patcher.stop()


def _not_installed() -> ValueError:
    """What RuntimeEnvironment.id raises when DataRobot answered without that name."""
    error = ValueError("Could not find the Execution Environment ID")
    error.__cause__ = StopIteration()
    return error


def test_execution_environment_not_set_uses_app_root(monkeypatch):
    """Test execution environment creation when DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT is not set."""
    monkeypatch.delenv("DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", raising=False)

    import importlib

    import infra.dr_mcp as mcp_infra

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.reset_mock()
    mcp_infra.pulumi.info.reset_mock()
    importlib.reload(mcp_infra)

    mcp_infra.pulumi.info.assert_any_call(
        "Using app directory as Docker build context for execution environment"
    )

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_called_once()
    _args, kwargs = mcp_infra.pulumi_datarobot.ExecutionEnvironment.call_args

    assert kwargs["programming_language"] == "python"
    assert "docker_context_path" in kwargs
    assert kwargs["opts"].retain_on_delete is False
    assert getattr(kwargs["opts"], "import_", None) is None

    # ExecutionEnvironment.get should not be called when env var is not set
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_not_called()


def test_execution_environment_name_override_imports_existing(monkeypatch):
    """Shared CI EE names import an existing DataRobot id instead of creating duplicates."""
    monkeypatch.delenv("DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", raising=False)
    monkeypatch.setenv(
        "DATAROBOT_MCP_EXECUTION_ENVIRONMENT_NAME",
        "ci-e2e-mcp-server-docker-ee",
    )

    existing = dr.ExecutionEnvironment.from_server_data(
        {
            "id": "ee-existing-id",
            "name": "ci-e2e-mcp-server-docker-ee",
            "created": "2026-08-27T00:00:00Z",
        }
    )
    monkeypatch.setattr(
        "datarobot.ExecutionEnvironment.list",
        MagicMock(return_value=[existing]),
    )

    import importlib

    import infra.dr_mcp as mcp_infra

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.reset_mock()
    mcp_infra.pulumi.info.reset_mock()
    importlib.reload(mcp_infra)

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_called_once()
    _args, kwargs = mcp_infra.pulumi_datarobot.ExecutionEnvironment.call_args
    assert kwargs["name"] == "ci-e2e-mcp-server-docker-ee"
    assert kwargs["opts"].import_ == "ee-existing-id"
    assert kwargs["opts"].retain_on_delete is True
    mcp_infra.pulumi.info.assert_any_call(
        "Importing existing execution environment: ee-existing-id (shared name ci-e2e-mcp-server-docker-ee)"
    )


def test_execution_environment_default_set(monkeypatch):
    """Test execution environment when DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT is set to default value."""
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT",
        "[DataRobot] Python 3 MCP",
    )

    import importlib

    import infra.dr_mcp as mcp_infra

    importlib.reload(mcp_infra)

    mcp_infra.pulumi.info.assert_any_call(
        "Using DataRobot execution environment: [DataRobot] Python 3 MCP."
    )

    # Check that ExecutionEnvironment.get was called with the correct parameters
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_called_once()
    _args, kwargs = mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.call_args

    assert kwargs["id"] == "python-3-mcp-id"
    assert kwargs["version_id"] is None

    # ExecutionEnvironment constructor should not be called when using default env
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_not_called()


def test_execution_environment_pinned_set(monkeypatch):
    """Test execution environment when pinned version ID is set."""
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT",
        "[DataRobot] Python 3 MCP",
    )
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
        "690cd2f698419673f938f7c4",
    )

    import importlib

    import infra.dr_mcp as mcp_infra

    importlib.reload(mcp_infra)

    mcp_infra.pulumi.info.assert_any_call(
        "Using DataRobot execution environment: [DataRobot] Python 3 MCP."
    )
    mcp_infra.pulumi.info.assert_any_call(
        "Using existing execution environment: python-3-mcp-id"
        " Version ID: 690cd2f698419673f938f7c4"
    )

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_called_once()
    _args, kwargs = mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.call_args

    assert kwargs["id"] == "python-3-mcp-id"
    assert kwargs["version_id"] == "690cd2f698419673f938f7c4"

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_not_called()


def test_execution_environment_custom_set(monkeypatch):
    """An environment's own name is found by exact name and used by its id."""
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", "Custom Execution Environment"
    )
    listing = MagicMock(
        return_value=[
            dr.ExecutionEnvironment.from_server_data(
                {"id": "custom-ee-id", "name": "Custom Execution Environment"}
            )
        ]
    )
    monkeypatch.setattr("datarobot.ExecutionEnvironment.list", listing)

    import importlib

    import infra.dr_mcp as mcp_infra

    importlib.reload(mcp_infra)

    listing.assert_called_once_with(search_for="Custom Execution Environment")
    mcp_infra.pulumi.info.assert_any_call(
        "Using existing execution environment: custom-ee-id Version ID: None"
    )

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_called_once()
    _args, kwargs = mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.call_args

    assert kwargs["id"] == "custom-ee-id"
    assert kwargs["version_id"] is None

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_not_called()


def test_resolve_execution_environment_version_not_found_returns_none(monkeypatch):
    """When pinned EE version is not found in DataRobot, warn and return None (use latest)."""
    from datarobot.errors import ClientError

    import infra.dr_mcp as mcp_infra

    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
        "a1b2c3d4e5f6071829364455",
    )
    monkeypatch.setattr(
        "datarobot.ExecutionEnvironmentVersion.get",
        MagicMock(side_effect=ClientError("Version not found", 404)),
    )

    version_id = mcp_infra.resolve_execution_environment_version(
        "ee-base-id",
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
    )

    assert version_id is None
    mcp_infra.pulumi.warn.assert_called_once()
    call_msg = mcp_infra.pulumi.warn.call_args[0][0]
    assert "a1b2c3d4e5f6071829364455" in call_msg
    assert "using latest" in call_msg


def test_resolve_execution_environment_version_found(monkeypatch):
    """When pinned version exists and build_status is SUCCESS, return its id."""
    from datarobot.enums import EXECUTION_ENVIRONMENT_VERSION_BUILD_STATUS

    import infra.dr_mcp as mcp_infra

    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
        "abcdef0123456789abcdef01",
    )
    mock_version = MagicMock()
    mock_version.id = "abcdef0123456789abcdef01"
    mock_version.build_status = EXECUTION_ENVIRONMENT_VERSION_BUILD_STATUS.SUCCESS
    monkeypatch.setattr(
        "datarobot.ExecutionEnvironmentVersion.get",
        MagicMock(return_value=mock_version),
    )

    version_id = mcp_infra.resolve_execution_environment_version(
        "ee-base-id",
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
    )

    assert version_id == "abcdef0123456789abcdef01"
    mcp_infra.pulumi.warn.assert_not_called()


def test_resolve_execution_environment_version_not_success_returns_none(monkeypatch):
    """When get() succeeds but build_status is not SUCCESS, return None with a warning."""
    import infra.dr_mcp as mcp_infra

    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
        "abcdef0123456789abcdef01",
    )
    mock_version = MagicMock()
    mock_version.id = "abcdef0123456789abcdef01"
    mock_version.build_status = "processing"
    monkeypatch.setattr(
        "datarobot.ExecutionEnvironmentVersion.get",
        MagicMock(return_value=mock_version),
    )

    version_id = mcp_infra.resolve_execution_environment_version(
        "ee-base-id",
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
    )

    assert version_id is None
    mcp_infra.pulumi.warn.assert_called_once()
    call_msg = mcp_infra.pulumi.warn.call_args[0][0]
    assert "abcdef0123456789abcdef01" in call_msg
    assert "using latest" in call_msg


def test_resolve_execution_environment_version_unset_returns_none(monkeypatch):
    """When env var is unset or invalid, return None without calling DR API."""
    import infra.dr_mcp as mcp_infra

    monkeypatch.delenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID", raising=False
    )
    mock_get = MagicMock()
    monkeypatch.setattr("datarobot.ExecutionEnvironmentVersion.get", mock_get)

    version_id = mcp_infra.resolve_execution_environment_version(
        "ee-base-id",
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
    )

    assert version_id is None
    mock_get.assert_not_called()
    mcp_infra.pulumi.warn.assert_not_called()


def test_reset_environment_between_tests():
    """Test to ensure that environment variables don't leak between tests."""
    assert os.environ.get("DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT") is None

    import importlib

    import infra.dr_mcp as mcp_infra

    importlib.reload(mcp_infra)

    # Default behavior should be to create a new execution environment
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_called_once()
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_not_called()


class TestGetDeploymentsAppFiles:
    def test_get_deployments_app_files_collects_app_python_files(
        self, tmp_path
    ) -> None:
        import infra.dr_mcp as mcp_infra

        app_root = tmp_path.parent / "dr_mcp"
        app_dir = app_root / "app"
        app_dir.mkdir(parents=True)
        (app_dir / "main.py").write_text("print('hi')\n", encoding="utf-8")
        actual = {name for _, name in mcp_infra.get_deployments_app_files()}
        # The pulumi_mocks fixture stubs the essential root files and the MCP server
        # code in app_root, mirroring a real rendered app where they always exist.
        expected = {
            "app/main.py",
            "pyproject.toml",
            "uv.lock",
            "start_server.sh",
            "mcp_core.zip",
        }
        assert actual == expected

    def test_get_deployments_app_files_excludes_test_paths(self, tmp_path) -> None:
        import infra.dr_mcp as mcp_infra

        app_root = tmp_path.parent / "dr_mcp"
        tests_dir = app_root / "tests"
        tests_dir.mkdir(parents=True)
        (tests_dir / "test_x.py").write_text("pass\n", encoding="utf-8")
        actual = {name for _, name in mcp_infra.get_deployments_app_files()}
        expected = "tests/test_x.py"
        assert expected not in actual

    def test_get_deployments_app_files_keeps_names_that_only_contain_an_excluded_word(
        self, tmp_path
    ) -> None:
        import infra.dr_mcp as mcp_infra

        app_root = tmp_path.parent / "dr_mcp"
        kept = [
            "app/environment.py",
            "app/tools/env_tools.py",
            "app/contests/rules.py",
            "app/examples_index.py",
        ]
        dropped = ["app/tests/test_tools.py", "app/examples/demo.py"]
        for name in kept + dropped:
            (app_root / name).parent.mkdir(parents=True, exist_ok=True)
            (app_root / name).write_text("pass\n", encoding="utf-8")

        bundled = {name for _, name in mcp_infra.get_deployments_app_files()}

        actual = bundled & set(kept + dropped)
        expected = set(kept)
        assert actual == expected


class TestInitialConfiguration:
    def test_resolve_mcp_deployment_type__default(self) -> None:
        import infra.dr_mcp as mcp_infra

        configuration = mcp_infra.InitialConfiguration("")

        assert (
            configuration.resolve_mcp_deployment_type()
            == mcp_infra.MCP_DEPLOYMENT_TYPE_SERVERLESS
        )

    @pytest.mark.parametrize("value", ["true", " TRUE ", "True"])
    def test_resolve_mcp_deployment_type_truthy_values_enable_workload(
        self, value: str
    ) -> None:
        import infra.dr_mcp as mcp_infra

        configuration = mcp_infra.InitialConfiguration(value)

        assert (
            configuration.resolve_mcp_deployment_type()
            == mcp_infra.MCP_DEPLOYMENT_TYPE_WORKLOAD
        )

    @pytest.mark.parametrize("value", ["false", " FALSE ", "False"])
    def test_resolve_mcp_deployment_type_falsy_values_enable_serverless(
        self, value: str
    ) -> None:
        import infra.dr_mcp as mcp_infra

        configuration = mcp_infra.InitialConfiguration(value)

        assert (
            configuration.resolve_mcp_deployment_type()
            == mcp_infra.MCP_DEPLOYMENT_TYPE_SERVERLESS
        )

    def test_resolve_mcp_deployment_type_exits_when_value_is_invalid(self) -> None:
        import infra.dr_mcp as mcp_infra

        configuration = mcp_infra.InitialConfiguration("invalid-type")
        with (
            patch.object(sys, "exit", side_effect=SystemExit(1)) as mock_exit,
            pytest.raises(SystemExit),
        ):
            configuration.resolve_mcp_deployment_type()
        actual = mock_exit.call_args.args[0]
        expected = 1
        assert actual == expected


def test_execution_environment_missing_python3_mcp_builds_from_dockerfile(monkeypatch):
    """A DataRobot without the Python 3 MCP environment builds one from the app's
    Dockerfile, as when no environment is set: nothing is pulled, and the version pin,
    which belongs to Python 3 MCP, is not looked up."""
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", "[DataRobot] Python 3 MCP"
    )
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
        "690cd2f698419673f938f7c4",
    )

    import importlib

    from datarobot_pulumi_utils.schema.exec_envs import RuntimeEnvironment

    import infra.dr_mcp as mcp_infra

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.reset_mock()
    mcp_infra.pulumi.warn.reset_mock()
    with patch.object(
        RuntimeEnvironment,
        "id",
        new_callable=PropertyMock,
        side_effect=_not_installed(),
    ) as runtime_id:
        importlib.reload(mcp_infra)

    assert runtime_id.call_count == 1  # only Python 3 MCP is tried, no 3.11 fallback
    mcp_infra.pulumi.warn.assert_any_call(
        "No execution environment for Python 3 MCP exists on this DataRobot "
        "installation. Building the execution environment from the app's Dockerfile "
        "instead."
    )
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_not_called()
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_called_once()
    _args, kwargs = mcp_infra.pulumi_datarobot.ExecutionEnvironment.call_args
    assert "docker_context_path" in kwargs


def test_execution_environment_lookup_failure_stops_the_run(monkeypatch):
    """A failed lookup (a timeout, a rejected key) is not "missing": nothing is built."""
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", "[DataRobot] Python 3 MCP"
    )

    import importlib

    from datarobot_pulumi_utils.schema.exec_envs import RuntimeEnvironment

    import infra.dr_mcp as mcp_infra

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.reset_mock()
    lookup_failed = ValueError("Could not find the Execution Environment ID")
    lookup_failed.__cause__ = ConnectionError("timed out")
    with (
        patch.object(
            RuntimeEnvironment,
            "id",
            new_callable=PropertyMock,
            side_effect=lookup_failed,
        ),
        pytest.raises(ValueError, match="Could not find the Execution Environment ID"),
    ):
        importlib.reload(mcp_infra)

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_not_called()
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_not_called()


# The custom model route and the workload generated-Dockerfile route.
ROUTE_SUFFIXES = [
    pytest.param("", id="custom-model"),
    pytest.param(" [Workload Generated Dockerfile]", id="workload"),
]
PINNED_VERSION_ID = "690cd2f698419673f938f7c4"


def _environment_mock() -> MagicMock:
    """pulumi_datarobot.ExecutionEnvironment, replaced by the autouse fixture."""
    return cast(MagicMock, mcp_ee.pulumi_datarobot.ExecutionEnvironment)


def _warn_mock() -> MagicMock:
    """pulumi.warn, replaced by the autouse fixture."""
    return cast(MagicMock, mcp_ee.pulumi.warn)


def _provision(monkeypatch, value: str, suffix: str = ""):
    monkeypatch.setenv("DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", value)
    _environment_mock().reset_mock()
    _warn_mock().reset_mock()
    return mcp_ee.provision_mcp_execution_environment(
        "[unittest] [dr_mcp]", resource_name_suffix=suffix
    )


def _list_returns(monkeypatch, *environments: tuple[str, str]) -> MagicMock:
    """Make the name search answer with SDK objects built from (id, name) pairs."""
    listing = MagicMock(
        return_value=[
            dr.ExecutionEnvironment.from_server_data({"id": env_id, "name": name})
            for env_id, name in environments
        ]
    )
    monkeypatch.setattr("datarobot.ExecutionEnvironment.list", listing)
    return listing


def _used_id() -> str:
    _environment_mock().assert_not_called()
    _args, kwargs = _environment_mock().get.call_args
    return kwargs["id"]


@pytest.mark.parametrize("suffix", ROUTE_SUFFIXES)
def test_own_name_is_used_with_its_version_pin(monkeypatch, suffix):
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID", PINNED_VERSION_ID
    )
    _list_returns(
        monkeypatch, ("a" * 24, "Team MCP EE (old)"), ("b" * 24, "Team MCP EE")
    )
    version_get = MagicMock(
        return_value=MagicMock(
            id=PINNED_VERSION_ID,
            build_status=EXECUTION_ENVIRONMENT_VERSION_BUILD_STATUS.SUCCESS,
        )
    )
    monkeypatch.setattr("datarobot.ExecutionEnvironmentVersion.get", version_get)

    _provision(monkeypatch, "Team MCP EE", suffix)

    version_get.assert_called_once_with("b" * 24, PINNED_VERSION_ID)
    assert _used_id() == "b" * 24
    _args, kwargs = _environment_mock().get.call_args
    assert kwargs["version_id"] == PINNED_VERSION_ID
    _warn_mock().assert_not_called()


@pytest.mark.parametrize("value", ["Python 3 MCP", "[DataRobot] Python 3 MCP"])
def test_platform_name_is_not_searched_as_an_own_name(monkeypatch, value):
    listing = _list_returns(monkeypatch)

    _provision(monkeypatch, value)

    listing.assert_not_called()
    assert _used_id() == "python-3-mcp-id"


@pytest.mark.parametrize(
    "environment_id", ["0123456789abcdef01234567", "0123456789ABCDEF01234567"]
)
def test_id_is_not_searched_as_an_own_name(monkeypatch, environment_id):
    listing = _list_returns(monkeypatch)

    _provision(monkeypatch, environment_id)

    listing.assert_not_called()
    assert _used_id() == environment_id


def test_own_name_holding_a_platform_name_finds_its_own_environment(monkeypatch):
    _list_returns(monkeypatch, ("c" * 24, "Team Python 3 MCP (patched)"))
    with patch.object(
        RuntimeEnvironment, "id", new_callable=PropertyMock, return_value="unused"
    ) as platform_id:
        _provision(monkeypatch, "Team Python 3 MCP (patched)")

    platform_id.assert_not_called()
    assert _used_id() == "c" * 24


def test_missing_own_name_holding_a_platform_name_uses_the_platform_one(monkeypatch):
    """Nothing has that name: the value's platform name applies, as before."""
    _list_returns(monkeypatch)

    _provision(monkeypatch, "Team Python 3 MCP (patched)")

    assert _used_id() == "python-3-mcp-id"
    _warn_mock().assert_not_called()


@pytest.mark.parametrize("suffix", ROUTE_SUFFIXES)
def test_missing_own_name_stops_the_deploy(monkeypatch, suffix):
    """Only an exact name counts; a name that is not DataRobot's own and is not found
    (a typo) stops the deploy instead of building an environment nobody asked for."""
    _list_returns(monkeypatch, ("a" * 24, "Team MCP EE (old)"))

    with pytest.raises(mcp_ee.ExecutionEnvironmentNotFoundError) as raised:
        _provision(monkeypatch, "Team MCP EE", suffix)

    assert str(raised.value) == (
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT='Team MCP EE': no execution "
        "environment of that name exists on this DataRobot installation. Fix the name "
        "(it must match the environment's name exactly), set the environment's "
        "24-character id instead, or leave DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT "
        "empty to build the environment from the app's Dockerfile."
    )
    _warn_mock().assert_not_called()
    _environment_mock().assert_not_called()
    _environment_mock().get.assert_not_called()


@pytest.mark.parametrize(
    "value", ["Python 3 MCP", "[DataRobot] Python 3 MCP", "Team Python 3 MCP (patched)"]
)
def test_missing_platform_environment_builds_from_dockerfile(monkeypatch, value):
    """A DataRobot environment this installation lacks still builds from the app's
    Dockerfile, whether named exactly, without the prefix or inside another value."""
    _list_returns(monkeypatch)
    with patch.object(
        RuntimeEnvironment,
        "id",
        new_callable=PropertyMock,
        side_effect=_not_installed(),
    ):
        _provision(monkeypatch, value)

    _warn_mock().assert_called_once_with(
        "No execution environment for Python 3 MCP exists on this DataRobot "
        "installation. Building the execution environment from the app's Dockerfile "
        "instead."
    )
    _environment_mock().get.assert_not_called()
    _environment_mock().assert_called_once()
    _args, kwargs = _environment_mock().call_args
    assert "docker_context_path" in kwargs


def test_failed_own_name_search_stops_the_deploy(monkeypatch):
    """A lookup that raises stops the deploy with its own error: no fallback."""
    refused = ClientError("403 client error: Forbidden", 403)
    monkeypatch.setattr(
        "datarobot.ExecutionEnvironment.list", MagicMock(side_effect=refused)
    )

    with pytest.raises(ClientError) as raised:
        _provision(monkeypatch, "Team MCP EE")

    assert raised.value is refused
    _environment_mock().assert_not_called()
    _environment_mock().get.assert_not_called()


def test_execution_environment_python311_requested_but_missing_builds_from_dockerfile(
    monkeypatch,
):
    monkeypatch.setenv(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT",
        "[DataRobot] Python 3.11 GenAI Agents",
    )

    import importlib

    from datarobot_pulumi_utils.schema.exec_envs import RuntimeEnvironment

    import infra.dr_mcp as mcp_infra

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.reset_mock()
    with patch.object(
        RuntimeEnvironment,
        "id",
        new_callable=PropertyMock,
        side_effect=_not_installed(),
    ):
        importlib.reload(mcp_infra)

    mcp_infra.pulumi_datarobot.ExecutionEnvironment.get.assert_not_called()
    mcp_infra.pulumi_datarobot.ExecutionEnvironment.assert_called_once()


def test_deployment_bundle_carries_the_server_source_as_one_archive():
    """The serverless bundle holds mcp_core/src as one file, not as loose files."""
    import infra.dr_mcp as mcp_infra

    app_dir = mcp_infra.deployments_application_path
    (app_dir / "app").mkdir(exist_ok=True)
    (app_dir / "app" / "main.py").write_text("", encoding="utf-8")
    package = app_dir / "mcp_core" / "src" / "datarobot_genai_mcp"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "server.py").write_text("X = 1\n", encoding="utf-8")

    files = dict((name, path) for path, name in mcp_infra.get_deployments_app_files())

    assert "app/main.py" in files
    assert "pyproject.toml" in files
    assert not [name for name in files if name.startswith("mcp_core/")]
    with zipfile.ZipFile(files["mcp_core.zip"]) as archive:
        assert archive.namelist() == [
            "datarobot_genai_mcp/__init__.py",
            "datarobot_genai_mcp/server.py",
        ]


def test_each_stack_writes_its_own_archive():
    """Two stacks deployed from one checkout must not write the same file."""
    import infra.dr_mcp as mcp_infra

    files = dict((name, path) for path, name in mcp_infra.get_deployments_app_files())

    archive = Path(files["mcp_core.zip"])
    assert archive.parent.parent.name == "custom_model"
    assert archive.parent.name not in ("", "custom_model")


def test_deploying_without_the_server_source_stops_with_a_message(tmp_path):
    """The server cannot start without mcp_core, so the deploy says so right away."""
    import infra.dr_mcp as mcp_infra

    core = mcp_infra.deployments_application_path / "mcp_core"
    # Only ever a temporary folder: the autouse fixture points the app there.
    assert tmp_path.parent in core.parents
    shutil.rmtree(core)

    with pytest.raises(RuntimeError, match="Restore the mcp_core folder"):
        mcp_infra.get_deployments_app_files()


def test_a_bundle_over_the_file_limit_warns(tmp_path):
    import infra.dr_mcp as mcp_infra

    tools = mcp_infra.deployments_application_path / "app" / "many_tools"
    assert tmp_path.parent in tools.parents
    tools.mkdir(parents=True, exist_ok=True)
    try:
        for number in range(100):
            (tools / f"tool_{number}.py").write_text("", encoding="utf-8")
        mcp_infra.pulumi.warn.reset_mock()

        files = mcp_infra.get_deployments_app_files()

        assert len(files) > 100
        message = mcp_infra.pulumi.warn.call_args.args[0]
        assert "at most 100" in message
        assert "ENABLE_MCP_ON_WORKLOAD_API=true" in message
    finally:
        shutil.rmtree(tools)
