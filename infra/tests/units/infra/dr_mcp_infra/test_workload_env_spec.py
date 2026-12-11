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

"""The container env vars and configuration the workload artifact is built with."""

import importlib
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pulumi
import pulumi_datarobot
import pytest

# The app name from this test's folder (<app>_infra), so the test holds for any app name.
APP_NAME = Path(__file__).resolve().parent.name.removesuffix("_infra")
workload = importlib.import_module(f"infra.{APP_NAME}_infra.workload")
mcp_utils = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_utils")

ASSET_NAME = "[unittest] [app]"
SECRET = "session-secret-value"

# Settings read by WorkloadContainerEnvironmentVars / WorkloadConfiguration.
_ENV_NAMES = (
    *(name.name for name in mcp_utils.MCPAppEnvironmentVarNames),
    *(name.name for name in workload.WorkloadConfigurationEnvVars),
    "AUTH_RESOLUTION_STRATEGY",
    "MCP_WORKLOAD_ENTRYPOINT",
    "PERPLEXITY_API_KEY",
    "TAVILY_API_KEY",
    "ATLASSIAN_API_TOKEN",
)


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Clean env, no user params, and a credential stub whose id names its resource."""
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SESSION_SECRET_KEY", SECRET)
    monkeypatch.setattr(workload, "MCP_USER_RUNTIME_PARAMETERS", [])
    monkeypatch.setattr(workload, "MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS", [])
    credential_cls = MagicMock(side_effect=lambda name, args: Mock(id=f"id:{name}"))
    monkeypatch.setattr(pulumi_datarobot, "ApiTokenCredential", credential_cls)
    monkeypatch.setattr(pulumi, "error", MagicMock())
    return credential_cls


def by_name(env_vars) -> dict:
    return {env_var.name: env_var for env_var in env_vars}


class TestCredentialEnvVar:
    def test_pulumi_object_references_the_credential(self) -> None:
        env_var = workload.WorkloadArtifactContainerDataRobotCredentialEnvVar(
            name="SESSION_SECRET_KEY", dr_credential_id="cred-1"
        )

        actual = env_var.to_pulumi_object()

        assert actual.source == "dr-credential"
        assert actual.name == "SESSION_SECRET_KEY"
        assert actual.dr_credential_id == "cred-1"
        assert actual.key == mcp_utils.DR_CREDENTIAL_API_TOKEN_KEY
        assert actual.value is None

    def test_from_user_credential_param_creates_a_credential(
        self, isolated: MagicMock
    ) -> None:
        param = mcp_utils.MCPRuntimeParameterAPITokenCredential(
            name="my_token", value="raw-token"
        )

        actual = workload.WorkloadArtifactContainerDataRobotCredentialEnvVar.from_user_runtime_param(
            param
        )

        isolated.assert_called_once()
        assert isolated.call_args.args[0].endswith("MY_TOKEN")
        assert actual.name == "MY_TOKEN"
        assert actual.source == "dr-credential"
        assert actual.key == mcp_utils.DR_CREDENTIAL_API_TOKEN_KEY
        assert actual.dr_credential_id == f"id:{isolated.call_args.args[0]}"


class TestStringEnvVar:
    def test_pulumi_object_carries_the_value_only(self) -> None:
        actual = workload.WorkloadArtifactSpecContainerEnvVar(
            name="USER_NAME", value="alice"
        ).to_pulumi_object()

        assert (actual.source, actual.name, actual.value) == (
            "string",
            "USER_NAME",
            "alice",
        )
        assert actual.dr_credential_id is None
        assert actual.key is None

    def test_from_user_param_keeps_name_value_and_type(self) -> None:
        param = mcp_utils.MCPRuntimeParameter(name="user_name", value="alice")

        actual = workload.WorkloadArtifactSpecContainerEnvVar.from_user_runtime_param(
            param
        )

        assert actual == workload.WorkloadArtifactSpecContainerEnvVar(
            name="USER_NAME", value="alice", source="string"
        )


class TestContainerEnvironmentVarsFromOsEnv:
    def test_a_session_secret_is_optional(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The server doesn't read it any more, so a deploy must not demand it.
        monkeypatch.delenv("SESSION_SECRET_KEY")

        env = workload.WorkloadContainerEnvironmentVars.from_os_env(ASSET_NAME)

        assert env.session_secret_key is None
        names = [variable.name for variable in env.to_pulumi_objects()]
        assert "SESSION_SECRET_KEY" not in names

    def test_defaults_match_the_deployment_path(self) -> None:
        env = workload.WorkloadContainerEnvironmentVars.from_os_env(ASSET_NAME)

        assert env.mcp_server_name == "datarobot-mcp-server"
        assert env.mcp_server_log_level == "WARNING"
        assert env.app_log_level == "INFO"
        assert env.mcp_server_tool_registration_duplicate_behavior == "warn"
        assert env.mcp_server_tool_registration_allow_empty_schema == "false"
        assert env.mcp_server_prompt_registration_duplicate_behavior == "warn"
        assert env.otel_attributes == "{}"
        assert env.otel_enabled == "true"
        assert env.otel_enabled_http_instrumentors == "false"
        assert env.otel_collector_base_url is None
        assert env.otel_entity_id is None
        assert env.auth_resolution_strategy == "http"
        assert env.mcp_enable_unauthenticated_well_known_route == "false"
        assert env.mcp_enable_oauth_claim_validation == "false"

    def test_session_secret_is_a_credential_reference(self) -> None:
        env = workload.WorkloadContainerEnvironmentVars.from_os_env(ASSET_NAME)

        assert env.session_secret_key.name == "SESSION_SECRET_KEY"
        assert env.session_secret_key.dr_credential_id == (
            f"id:{ASSET_NAME} Session Secret Key"
        )
        assert SECRET not in repr(env)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("TRUE", "true"),
            (" yes ", "true"),
            ("1", "true"),
            ("on", "true"),
            ("off", "false"),
            ("nonsense", "false"),
        ],
    )
    def test_boolean_flags_are_normalized(
        self, monkeypatch: pytest.MonkeyPatch, raw: str, expected: str
    ) -> None:
        monkeypatch.setenv("MCP_ENABLE_OAUTH_CLAIM_VALIDATION", raw)

        env = workload.WorkloadContainerEnvironmentVars.from_os_env(ASSET_NAME)

        assert env.mcp_enable_oauth_claim_validation == expected

    def test_user_params_are_carried_over(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            workload,
            "MCP_USER_RUNTIME_PARAMETERS",
            [mcp_utils.MCPRuntimeParameter(name="user_name", value="alice")],
        )
        monkeypatch.setattr(
            workload,
            "MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS",
            [mcp_utils.MCPRuntimeParameterAPITokenCredential(name="tok", value="raw")],
        )

        objects = by_name(
            workload.WorkloadContainerEnvironmentVars.from_os_env(
                ASSET_NAME
            ).to_pulumi_objects()
        )

        assert objects["USER_NAME"].value == "alice"
        assert objects["TOK"].source == "dr-credential"
        assert objects["TOK"].value is None


class TestContainerEnvironmentVarsToPulumiObjects:
    def test_every_setting_becomes_an_env_var(self) -> None:
        objects = by_name(
            workload.WorkloadContainerEnvironmentVars.from_os_env(
                ASSET_NAME
            ).to_pulumi_objects()
        )

        for name in (
            "MCP_SERVER_NAME",
            "MCP_SERVER_LOG_LEVEL",
            "APP_LOG_LEVEL",
            "MCP_SERVER_TOOL_REGISTRATION_DUPLICATE_BEHAVIOR",
            "MCP_SERVER_TOOL_REGISTRATION_ALLOW_EMPTY_SCHEMA",
            "MCP_SERVER_PROMPT_REGISTRATION_DUPLICATE_BEHAVIOR",
            "OTEL_ATTRIBUTES",
            "OTEL_ENABLED",
            "OTEL_ENABLED_HTTP_INSTRUMENTORS",
            "AUTH_RESOLUTION_STRATEGY",
            "MCP_ENABLE_UNAUTHENTICATED_WELL_KNOWN_ROUTE",
            "MCP_ENABLE_OAUTH_CLAIM_VALIDATION",
            "SESSION_SECRET_KEY",
        ):
            assert name in objects, name
        assert objects["SESSION_SECRET_KEY"].source == "dr-credential"
        assert objects["MCP_SERVER_NAME"].source == "string"

    def test_tool_flags_ride_along(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", "tavily")

        objects = by_name(
            workload.WorkloadContainerEnvironmentVars.from_os_env(
                ASSET_NAME
            ).to_pulumi_objects()
        )

        assert objects["ENABLE_TAVILY_TOOLS"].value == "true"
        assert objects["ENABLE_JIRA_TOOLS"].value == "false"

    def test_optional_otel_settings_are_dropped_when_unset(self) -> None:
        objects = by_name(
            workload.WorkloadContainerEnvironmentVars.from_os_env(
                ASSET_NAME
            ).to_pulumi_objects()
        )

        assert "OTEL_COLLECTOR_BASE_URL" not in objects
        assert "OTEL_ENTITY_ID" not in objects

    def test_optional_otel_settings_are_added_when_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OTEL_COLLECTOR_BASE_URL", "https://otel.example.com")
        monkeypatch.setenv("OTEL_ENTITY_ID", "entity-1")

        objects = by_name(
            workload.WorkloadContainerEnvironmentVars.from_os_env(
                ASSET_NAME
            ).to_pulumi_objects()
        )

        assert objects["OTEL_COLLECTOR_BASE_URL"].value == "https://otel.example.com"
        assert objects["OTEL_ENTITY_ID"].value == "entity-1"

    def test_names_are_unique(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OTEL_COLLECTOR_BASE_URL", "https://otel.example.com")
        monkeypatch.setenv("OTEL_ENTITY_ID", "entity-1")

        names = [
            env_var.name
            for env_var in workload.WorkloadContainerEnvironmentVars.from_os_env(
                ASSET_NAME
            ).to_pulumi_objects()
        ]

        assert len(names) == len(set(names))


class TestWorkloadConfigurationFromOsEnv:
    def test_defaults(self) -> None:
        config = workload.WorkloadConfiguration.from_os_env(ASSET_NAME)

        assert config.workload_importance == "high"
        assert config.artifact_type == "mcp"
        assert config.artifact_status == "locked"
        assert config.container_group_replica_count == 1
        assert config.container_cpu == 1.0
        assert config.container_memory == workload.DEFAULT_WORKLOAD_MEMORY_BYTES
        assert config.container_name == workload.WORKLOAD_CONTAINER_NAME
        assert config.container_port == workload.DEFAULT_WORKLOAD_CONTAINER_PORT
        assert config.container_routes is None
        assert config.container_environment_variables

    def test_overrides_are_parsed_to_their_types(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_WORKLOAD_IMPORTANCE", "low")
        monkeypatch.setenv("MCP_WORKLOAD_ARTIFACT_STATUS", "draft")
        monkeypatch.setenv("MCP_WORKLOAD_REPLICA_COUNT", "3")
        monkeypatch.setenv("MCP_WORKLOAD_CPU", "0.5")
        monkeypatch.setenv("MCP_WORKLOAD_MEMORY", "1073741824")
        monkeypatch.setenv("MCP_WORKLOAD_CONTAINER_PORT", "9000")

        config = workload.WorkloadConfiguration.from_os_env(ASSET_NAME)

        assert config.workload_importance == "low"
        assert config.artifact_status == "draft"
        assert config.container_group_replica_count == 3
        assert config.container_cpu == 0.5
        assert config.container_memory == 1073741824
        assert config.container_port == 9000

    def test_well_known_route_opened_when_flag_on(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_ENABLE_UNAUTHENTICATED_WELL_KNOWN_ROUTE", "true")

        config = workload.WorkloadConfiguration.from_os_env(ASSET_NAME)

        assert config.container_routes is not None
        assert len(config.container_routes) == 1


class TestWorkloadConfigurationEntrypoint:
    def test_invalid_json_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MCP_WORKLOAD_ENTRYPOINT", "[not json")

        with pytest.raises(RuntimeError, match="not valid JSON"):
            workload.WorkloadConfiguration.resolve_workload_entrypoint()

    def test_json_must_be_a_list_of_strings(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_WORKLOAD_ENTRYPOINT", '["python", 3]')

        with pytest.raises(RuntimeError, match="list of strings"):
            workload.WorkloadConfiguration.resolve_workload_entrypoint()

    def test_json_list_is_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MCP_WORKLOAD_ENTRYPOINT", '["python", "-m", "app"]')

        actual = workload.WorkloadConfiguration.resolve_workload_entrypoint()

        assert actual == ["python", "-m", "app"]

    def test_comma_separated_is_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MCP_WORKLOAD_ENTRYPOINT", "sh, start_server.sh ,")

        actual = workload.WorkloadConfiguration.resolve_workload_entrypoint()

        assert actual == ["sh", "start_server.sh"]

    def test_default_is_a_fresh_copy(self) -> None:
        first = workload.WorkloadConfiguration.resolve_workload_entrypoint()
        first.append("mutated")

        actual = workload.WorkloadConfiguration.resolve_workload_entrypoint()

        assert actual == workload.DEFAULT_GENERATED_ENTRYPOINT


class TestWorkloadBuilderFromImageUri:
    def test_is_not_implemented_and_builds_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        artifact_cls = MagicMock()
        monkeypatch.setattr(pulumi_datarobot, "Artifact", artifact_cls)
        builder = workload.WorkloadBuilder(ASSET_NAME, workload.WorkloadConfiguration())

        actual = builder.build_from_image_uri("artifact", "registry/image:tag")

        assert actual is None
        artifact_cls.assert_not_called()
