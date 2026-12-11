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

"""Which optional API keys become MCP server credentials, and in what shape."""

import importlib
import importlib.util
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, Mock

import pulumi
import pulumi_datarobot
import pytest

# The app name from this test's folder (<app>_infra), so the test holds for any app name.
APP_NAME = Path(__file__).resolve().parent.name.removesuffix("_infra")
api_keys = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_api_keys")

# Every variable the module reads; cleared so the host's .env cannot leak in.
_ENV_NAMES = (
    "PERPLEXITY_API_KEY",
    "TAVILY_API_KEY",
    "ATLASSIAN_API_TOKEN",
    "ATLASSIAN_EMAIL",
    "ATLASSIAN_SITE_URL",
    "AUTH_RESOLUTION_STRATEGY",
    "MCP_CLI_CONFIGS",
    "ENABLE_JIRA_TOOLS",
    "ENABLE_CONFLUENCE_TOOLS",
    "ENABLE_PERPLEXITY_TOOLS",
    "ENABLE_TAVILY_TOOLS",
)

ALL_KEYS = {
    "PERPLEXITY_API_KEY": "pplx-value",
    "TAVILY_API_KEY": "tvly-value",
    "ATLASSIAN_API_TOKEN": "atl-token",
    "ATLASSIAN_EMAIL": "someone@example.com",
    "ATLASSIAN_SITE_URL": "https://example.atlassian.net",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def credential_cls(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Stand-in for ApiTokenCredential whose id names the resource it was built as."""
    cls = MagicMock(side_effect=lambda name, args: Mock(id=f"id:{name}"))
    monkeypatch.setattr(pulumi_datarobot, "ApiTokenCredential", cls)
    monkeypatch.setattr(pulumi_datarobot, "ApiTokenCredentialArgs", MagicMock())
    monkeypatch.setattr(pulumi, "info", MagicMock())
    return cls


def load_fresh(monkeypatch: pytest.MonkeyPatch, **variables: str) -> ModuleType:
    """Run the module's import-time registration again under ``variables``.

    A separate module object, so the copy every other module imported (and the
    lists they hold) stays untouched.
    """
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location(
        f"_fresh_{APP_NAME}_mcp_api_keys", api_keys.__file__
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def registered_keys(module: ModuleType) -> list[str]:
    return [param.key for param in module.custom_model_runtime_parameters]


class TestParseMcpCliConfigs:
    def test_unset_is_empty(self) -> None:
        assert api_keys._parse_mcp_cli_configs() == set()

    def test_splits_trims_lowercases_and_drops_blanks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", " Jira, ,PERPLEXITY ,")
        assert api_keys._parse_mcp_cli_configs() == {"jira", "perplexity"}


class TestAuthResolutionStrategy:
    def test_defaults_to_http(self) -> None:
        assert api_keys.auth_resolution_strategy() == "http"

    def test_explicit_value_wins_and_is_normalized(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AUTH_RESOLUTION_STRATEGY", "  CONFIG ")
        monkeypatch.setenv("MCP_CLI_CONFIGS", "jira")
        assert api_keys.auth_resolution_strategy() == "config"

    def test_explicit_value_beats_config_auth_choice(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AUTH_RESOLUTION_STRATEGY", "http")
        monkeypatch.setenv("MCP_CLI_CONFIGS", "config_auth")
        assert api_keys.auth_resolution_strategy() == "http"

    def test_config_auth_cli_choice_selects_config(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", "tavily,Config_Auth")
        assert api_keys.auth_resolution_strategy() == "config"


class TestToolsEnabled:
    @pytest.mark.parametrize(
        ("variables", "expected"),
        [
            ({}, False),
            ({"ENABLE_JIRA_TOOLS": " TRUE "}, True),
            ({"ENABLE_CONFLUENCE_TOOLS": "true"}, True),
            ({"ENABLE_JIRA_TOOLS": "false"}, False),
            ({"MCP_CLI_CONFIGS": "jira"}, True),
            ({"MCP_CLI_CONFIGS": "confluence"}, True),
            ({"MCP_CLI_CONFIGS": "tavily"}, False),
        ],
    )
    def test_atlassian(
        self, monkeypatch: pytest.MonkeyPatch, variables: dict, expected: bool
    ) -> None:
        for name, value in variables.items():
            monkeypatch.setenv(name, value)
        assert api_keys._atlassian_tools_enabled() is expected

    @pytest.mark.parametrize(
        ("variables", "expected"),
        [
            ({}, False),
            ({"ENABLE_PERPLEXITY_TOOLS": "True"}, True),
            ({"ENABLE_PERPLEXITY_TOOLS": "no"}, False),
            ({"MCP_CLI_CONFIGS": "perplexity"}, True),
        ],
    )
    def test_perplexity(
        self, monkeypatch: pytest.MonkeyPatch, variables: dict, expected: bool
    ) -> None:
        for name, value in variables.items():
            monkeypatch.setenv(name, value)
        assert api_keys._perplexity_tools_enabled() is expected

    @pytest.mark.parametrize(
        ("variables", "expected"),
        [
            ({}, False),
            ({"ENABLE_TAVILY_TOOLS": "true"}, True),
            ({"ENABLE_TAVILY_TOOLS": "1"}, False),
            ({"MCP_CLI_CONFIGS": "tavily"}, True),
        ],
    )
    def test_tavily(
        self, monkeypatch: pytest.MonkeyPatch, variables: dict, expected: bool
    ) -> None:
        for name, value in variables.items():
            monkeypatch.setenv(name, value)
        assert api_keys._tavily_tools_enabled() is expected


class TestDrCredentialEnvVar:
    def test_references_the_credential_by_id_only(self) -> None:
        actual = api_keys.dr_credential_env_var("TAVILY_API_KEY", "cred-123")
        expected = {
            "name": "TAVILY_API_KEY",
            "source": "dr-credential",
            "drCredentialId": "cred-123",
            "key": "apiToken",
        }
        assert actual == expected


class TestCredentialRegistration:
    def test_config_mode_registers_every_key_in_order(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch,
            AUTH_RESOLUTION_STRATEGY="config",
            MCP_CLI_CONFIGS="perplexity,tavily,jira",
            **ALL_KEYS,
        )

        assert registered_keys(module) == list(ALL_KEYS)
        assert credential_cls.call_count == len(ALL_KEYS)

    def test_runtime_parameters_carry_the_credential_id_not_the_secret(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch,
            AUTH_RESOLUTION_STRATEGY="config",
            ENABLE_TAVILY_TOOLS="true",
            TAVILY_API_KEY="tvly-value",
        )

        (param,) = module.custom_model_runtime_parameters
        assert param.key == "TAVILY_API_KEY"
        assert param.type == "credential"
        assert param.value.startswith("id:")
        assert "tvly-value" not in str(param.value)
        assert "Tavily" in credential_cls.call_args.args[0]

    def test_workload_env_vars_mirror_the_runtime_parameters(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch,
            AUTH_RESOLUTION_STRATEGY="config",
            MCP_CLI_CONFIGS="perplexity,tavily,jira",
            **ALL_KEYS,
        )

        env_vars = module.workload_credential_env_vars()

        assert [entry["name"] for entry in env_vars] == registered_keys(module)
        assert [entry["drCredentialId"] for entry in env_vars] == [
            param.value for param in module.custom_model_runtime_parameters
        ]
        assert {entry["source"] for entry in env_vars} == {"dr-credential"}
        for secret in ALL_KEYS.values():
            assert secret not in str(env_vars)

    def test_http_mode_registers_nothing_even_with_keys(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch, MCP_CLI_CONFIGS="perplexity,tavily,jira", **ALL_KEYS
        )

        assert registered_keys(module) == []
        assert module.workload_credential_env_vars() == []
        credential_cls.assert_not_called()

    def test_keys_for_disabled_tools_are_not_registered(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch, MCP_CLI_CONFIGS="config_auth,predictive", **ALL_KEYS
        )

        assert registered_keys(module) == []
        credential_cls.assert_not_called()

    def test_enabled_tool_without_a_key_registers_nothing(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch,
            MCP_CLI_CONFIGS="config_auth,perplexity,tavily,jira",
            PERPLEXITY_API_KEY="   ",
        )

        assert registered_keys(module) == []

    def test_atlassian_email_and_site_are_optional(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch,
            AUTH_RESOLUTION_STRATEGY="config",
            ENABLE_CONFLUENCE_TOOLS="true",
            ATLASSIAN_API_TOKEN="atl-token",
        )

        assert registered_keys(module) == ["ATLASSIAN_API_TOKEN"]

    def test_atlassian_email_alone_is_not_registered_without_token(
        self, monkeypatch: pytest.MonkeyPatch, credential_cls: MagicMock
    ) -> None:
        module = load_fresh(
            monkeypatch,
            AUTH_RESOLUTION_STRATEGY="config",
            ENABLE_JIRA_TOOLS="true",
            ATLASSIAN_EMAIL="someone@example.com",
            ATLASSIAN_SITE_URL="https://example.atlassian.net",
        )

        assert registered_keys(module) == []
