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

"""Which Workload build path the stack program takes, and what it exports from it."""

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pulumi
import pytest

import infra

# The app name from the sibling <app>_infra package folder, so the test holds for any app name.
APP_NAME = next(
    path.name.removesuffix("_infra")
    for path in Path(__file__).resolve().parent.iterdir()
    if path.is_dir() and path.name.endswith("_infra")
)
# Located, not imported: importing runs the stack program.
_app_spec = importlib.util.find_spec(f"infra.{APP_NAME}")
assert _app_spec is not None and _app_spec.origin is not None
APP_MODULE_PATH = _app_spec.origin
workload = importlib.import_module(f"infra.{APP_NAME}_infra.workload")
mcp_bundle = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_bundle")
mcp_ee = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_execution_environment")
deployment = importlib.import_module(f"infra.{APP_NAME}_infra.deployment")


@pytest.fixture(autouse=True)
def workload_stubs(monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
    """Stub every collaborator the module wires together, and pick the workload path."""
    monkeypatch.setenv("ENABLE_MCP_ON_WORKLOAD_API", "true")
    monkeypatch.delenv("MCP_WORKLOAD_IMAGE_URI", raising=False)
    monkeypatch.setattr(pulumi, "export", MagicMock())
    monkeypatch.setattr(pulumi, "info", MagicMock())
    monkeypatch.setattr(pulumi, "error", MagicMock())

    provider_output = MagicMock()
    provider_output.to_dict.return_value = {
        "execution_environment": "ee",
        "deployment": None,
        "mcp_server_mcp_endpoint": "https://example.com/mcp",
        "mcp_server_base_endpoint": "https://example.com/",
        "mcp_custom_model_runtime_parameters": ["param"],
    }
    provider_cls = MagicMock()
    provider_cls.return_value.provision_mcp_server.return_value = provider_output
    stubs = {
        "from_image_uri": MagicMock(
            return_value={
                "execution_environment": None,
                "deployment": None,
                "mcp_server_mcp_endpoint": "https://image.example.com/mcp",
                "mcp_server_base_endpoint": "https://image.example.com/",
                "mcp_custom_model_runtime_parameters": [],
            }
        ),
        "configuration": MagicMock(),
        "builder": MagicMock(),
        "provided": MagicMock(),
        "generated": MagicMock(),
        "provider": provider_cls,
        "bundler": MagicMock(),
        "execution_environment": MagicMock(return_value=MagicMock(name="ee")),
        "serverless": MagicMock(),
    }
    stubs["configuration"].resolve_workload_entrypoint.return_value = ["sh", "x.sh"]
    for name, stub in (
        ("provision_workload_mcp_server_from_image_uri", stubs["from_image_uri"]),
        ("WorkloadConfiguration", stubs["configuration"]),
        ("WorkloadBuilder", stubs["builder"]),
        ("WorkloadProvidedDockerfileManager", stubs["provided"]),
        ("WorkloadGeneratedDockerfileManager", stubs["generated"]),
        ("WorkloadProvider", stubs["provider"]),
    ):
        monkeypatch.setattr(workload, name, stub)
    monkeypatch.setattr(mcp_bundle, "FileBundler", stubs["bundler"])
    monkeypatch.setattr(
        mcp_ee, "provision_mcp_execution_environment", stubs["execution_environment"]
    )
    monkeypatch.setattr(
        deployment, "provision_deployment_mcp_server", stubs["serverless"]
    )
    return stubs


def run_stack_program(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Execute the stack program as a separate module, leaving the imported one alone."""
    name = f"infra._{APP_NAME}_under_test"
    spec = importlib.util.spec_from_file_location(name, APP_MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def test_image_uri_deploys_the_prebuilt_image(
    monkeypatch: pytest.MonkeyPatch, workload_stubs: dict[str, MagicMock]
) -> None:
    monkeypatch.setenv("MCP_WORKLOAD_IMAGE_URI", "  registry.example.com/mcp:1.0 ")

    module = run_stack_program(monkeypatch)

    workload_stubs["from_image_uri"].assert_called_once_with(
        mcp_server_asset_name=module.mcp_server_asset_name,
        workload_image_uri="registry.example.com/mcp:1.0",
    )
    assert module.mcp_server_mcp_endpoint == "https://image.example.com/mcp"
    workload_stubs["provider"].assert_not_called()
    workload_stubs["serverless"].assert_not_called()


def test_provided_dockerfile_builds_from_the_app_dockerfile(
    monkeypatch: pytest.MonkeyPatch, workload_stubs: dict[str, MagicMock]
) -> None:
    bundler = workload_stubs["bundler"]
    bundler.resolve_dockerfile_relative_path.return_value = "Dockerfile"

    module = run_stack_program(monkeypatch)

    app_path = infra.project_dir.parent / APP_NAME
    bundler.assert_called_once_with(
        deployment_app_abs_path=app_path, project_dir_abs_path=infra.project_dir
    )
    workload_stubs["configuration"].from_os_env.assert_called_once_with(
        module.mcp_server_asset_name
    )
    workload_stubs["builder"].assert_called_once_with(
        module.mcp_server_asset_name,
        workload_stubs["configuration"].from_os_env.return_value,
    )
    workload_stubs["provided"].assert_called_once_with(
        module.mcp_server_asset_name,
        "Dockerfile",
        bundler.return_value,
        workload_stubs["builder"].return_value,
    )
    workload_stubs["provider"].assert_called_once_with(
        workload_stubs["provided"].return_value
    )
    workload_stubs["generated"].assert_not_called()
    workload_stubs["execution_environment"].assert_not_called()
    assert module.mcp_server_mcp_endpoint == "https://example.com/mcp"
    assert module.mcp_server_base_endpoint == "https://example.com/"
    assert module.execution_environment == "ee"
    assert module.deployment is None
    assert module.mcp_custom_model_runtime_parameters == ["param"]


def test_no_dockerfile_builds_from_a_generated_one(
    monkeypatch: pytest.MonkeyPatch, workload_stubs: dict[str, MagicMock]
) -> None:
    workload_stubs["bundler"].resolve_dockerfile_relative_path.return_value = None

    module = run_stack_program(monkeypatch)

    workload_stubs["execution_environment"].assert_called_once_with(
        module.mcp_server_asset_name,
        resource_name_suffix=" [Workload Generated Dockerfile]",
    )
    workload_stubs["generated"].assert_called_once_with(
        module.mcp_server_asset_name,
        workload_stubs["execution_environment"].return_value,
        workload_stubs["bundler"].return_value,
        workload_stubs["builder"].return_value,
        ["sh", "x.sh"],
    )
    workload_stubs["provider"].assert_called_once_with(
        workload_stubs["generated"].return_value
    )
    workload_stubs["provided"].assert_not_called()


def test_generated_dockerfile_without_execution_environment_fails(
    monkeypatch: pytest.MonkeyPatch, workload_stubs: dict[str, MagicMock]
) -> None:
    workload_stubs["bundler"].resolve_dockerfile_relative_path.return_value = None
    workload_stubs["execution_environment"].return_value = None

    with pytest.raises(RuntimeError, match="execution environment is required"):
        run_stack_program(monkeypatch)

    pulumi.error.assert_called_once()  # type: ignore[attr-defined]
    workload_stubs["provider"].assert_not_called()


def test_serverless_is_the_default(
    monkeypatch: pytest.MonkeyPatch, workload_stubs: dict[str, MagicMock]
) -> None:
    monkeypatch.delenv("ENABLE_MCP_ON_WORKLOAD_API")

    module = run_stack_program(monkeypatch)

    workload_stubs["serverless"].assert_called_once_with(
        mcp_server_asset_name=module.mcp_server_asset_name,
        get_deployments_app_files=module.get_deployments_app_files,
    )
    workload_stubs["provider"].assert_not_called()
    workload_stubs["from_image_uri"].assert_not_called()
