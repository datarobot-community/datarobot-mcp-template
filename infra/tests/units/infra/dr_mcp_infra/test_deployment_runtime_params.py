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

"""The runtime parameters and target type the serverless custom model is built with."""

import importlib
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pulumi_datarobot
import pytest

# The app name from this test's folder (<app>_infra), so the test holds for any app name.
APP_NAME = Path(__file__).resolve().parent.name.removesuffix("_infra")
deployment = importlib.import_module(f"infra.{APP_NAME}_infra.deployment")
mcp_utils = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_utils")
# Reuse the sibling test module's stubs so both files stub the same resources.
_sibling = importlib.import_module(f"{__package__}.test_deployment")
stub_deployment = _sibling.stub_deployment
RuntimeParam = _sibling.RuntimeParam

SECRET = "session-secret-value"
_ENV_NAMES = (
    "SESSION_SECRET_KEY",
    "OTEL_COLLECTOR_BASE_URL",
    "OTEL_ENTITY_ID",
    "USE_MCP_TARGET_TYPE",
    "MCP_CLI_CONFIGS",
    "AUTH_RESOLUTION_STRATEGY",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(deployment, "MCP_USER_RUNTIME_PARAMETERS", [])
    monkeypatch.setattr(deployment, "MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS", [])


def provision(mocks: dict) -> dict:
    result = deployment.provision_deployment_mcp_server(
        mcp_server_asset_name="srv", get_deployments_app_files=list
    )
    kwargs = mocks["custom_model_cls"].call_args.kwargs
    return {
        "result": result,
        "kwargs": kwargs,
        "params": {p.key: p for p in kwargs["runtime_parameter_values"]},
    }


class TestServerlessRuntimeParameter:
    def test_from_user_param_keeps_name_value_and_type(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            pulumi_datarobot, "CustomModelRuntimeParameterValueArgs", RuntimeParam
        )
        param = mcp_utils.MCPRuntimeParameter(name="user_name", value="alice")

        actual = deployment.ServerlessRuntimeParameter.from_user_runtime_param(
            param
        ).to_pulumi_object()

        assert actual == RuntimeParam(key="USER_NAME", type="string", value="alice")


class TestServerlessRuntimeCredentialParameter:
    def test_from_user_param_stores_a_credential_id_not_the_secret(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            pulumi_datarobot, "CustomModelRuntimeParameterValueArgs", RuntimeParam
        )
        credential_cls = MagicMock(return_value=Mock(id="cred-id"))
        monkeypatch.setattr(pulumi_datarobot, "ApiTokenCredential", credential_cls)
        monkeypatch.setattr(pulumi_datarobot, "ApiTokenCredentialArgs", MagicMock())
        param = mcp_utils.MCPRuntimeParameterAPITokenCredential(
            name="my_token", value="raw-token"
        )

        actual = (
            deployment.ServerlessRuntimeCredentialParameter.from_user_runtime_param(
                param
            ).to_pulumi_object()
        )

        assert actual == RuntimeParam(
            key="MY_TOKEN", type="credential", value="cred-id"
        )
        assert credential_cls.call_args.args[0].endswith("MY_TOKEN")


class TestProvisionRuntimeParameters:
    def test_defaults(self) -> None:
        with stub_deployment() as mocks:
            params = provision(mocks)["params"]

        assert params["mcp_server_name"].value == "datarobot-mcp-server"
        assert params["mcp_server_log_level"].value == "WARNING"
        assert params["auth_resolution_strategy"].value == "http"
        assert params["otel_enabled"].value == "true"
        assert params["enable_jira_tools"].type == "boolean"
        assert "SESSION_SECRET_KEY" not in params
        assert "otel_collector_base_url" not in params
        assert "otel_entity_id" not in params

    def test_session_secret_is_a_credential_and_a_secret_export(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SESSION_SECRET_KEY", SECRET)
        with stub_deployment() as mocks:
            credential_cls = deployment.pulumi_datarobot.ApiTokenCredential
            params = provision(mocks)["params"]
            export = deployment.pulumi.export

            param = params["SESSION_SECRET_KEY"]
            assert param.type == "credential"
            assert param.value is credential_cls.return_value.id
            assert SECRET not in str(param.value)
            name, value = next(
                call.args
                for call in export.call_args_list
                if call.args[0] == "SESSION_SECRET_KEY"
            )
            assert value.apply(lambda v: v) == SECRET
            assert isinstance(value, deployment.pulumi.Output)

    def test_optional_otel_settings_are_added_when_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OTEL_COLLECTOR_BASE_URL", "https://otel.example.com")
        monkeypatch.setenv("OTEL_ENTITY_ID", "entity-1")
        with stub_deployment() as mocks:
            params = provision(mocks)["params"]

        assert params["otel_collector_base_url"].value == "https://otel.example.com"
        assert params["otel_entity_id"].value == "entity-1"

    def test_user_params_are_appended(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            deployment,
            "MCP_USER_RUNTIME_PARAMETERS",
            [mcp_utils.MCPRuntimeParameter(name="user_name", value="alice")],
        )
        monkeypatch.setattr(
            deployment,
            "MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS",
            [mcp_utils.MCPRuntimeParameterAPITokenCredential(name="tok", value="raw")],
        )
        with stub_deployment() as mocks:
            params = provision(mocks)["params"]

        assert params["USER_NAME"].value == "alice"
        assert params["TOK"].type == "credential"

    def test_cli_choices_set_tool_flags(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", "jira,dynamic_tools")
        with stub_deployment() as mocks:
            params = provision(mocks)["params"]

        assert params["enable_jira_tools"].value == "true"
        assert params["enable_gdrive_tools"].value == "false"
        assert params["mcp_server_register_dynamic_tools_on_startup"].value == "true"

    def test_keys_are_unique(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SESSION_SECRET_KEY", SECRET)
        monkeypatch.setenv("OTEL_COLLECTOR_BASE_URL", "https://otel.example.com")
        monkeypatch.setenv("OTEL_ENTITY_ID", "entity-1")
        with stub_deployment() as mocks:
            kwargs = provision(mocks)["kwargs"]

        keys = [p.key for p in kwargs["runtime_parameter_values"]]
        assert len(keys) == len(set(keys))


class TestTargetType:
    def test_mcp_target_type_by_default(self) -> None:
        with stub_deployment() as mocks:
            kwargs = provision(mocks)["kwargs"]

        assert (kwargs["target_type"], kwargs["target_name"]) == ("MCP", None)

    @pytest.mark.parametrize("value", ["false", "FALSE", "no"])
    def test_unstructured_for_older_environments(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("USE_MCP_TARGET_TYPE", value)
        with stub_deployment() as mocks:
            kwargs = provision(mocks)["kwargs"]

        assert (kwargs["target_type"], kwargs["target_name"]) == (
            "Unstructured",
            "resultText",
        )


class TestProvisionResult:
    def test_endpoints_point_at_the_deployment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DATAROBOT_ENDPOINT", "https://app.example.com/api/v2/")
        with stub_deployment() as mocks:
            result = provision(mocks)["result"]

        assert result["mcp_server_mcp_endpoint"] == (
            "https://app.example.com/api/v2/deployments/dep-id/directAccess/mcp"
        )
        assert result["mcp_server_base_endpoint"] == (
            "https://app.example.com/api/v2/deployments/dep-id/directAccess/"
        )
        assert result["deployment"] is mocks["deployment"]
        assert result["execution_environment"] is mocks["execution_environment"]
