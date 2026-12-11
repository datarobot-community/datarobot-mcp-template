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

"""How MCP_CLI_CONFIGS and per-tool env vars turn into the server's tool flags."""

import importlib
from pathlib import Path

import pytest

# The app name from this test's folder (<app>_infra), so the test holds for any app name.
APP_NAME = Path(__file__).resolve().parent.name.removesuffix("_infra")
cli_configs = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_cli_configs")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MCP_CLI_CONFIGS", raising=False)
    for env_key, _ in (*cli_configs.TOOL_FLAGS, *cli_configs.DYNAMIC_FLAGS):
        monkeypatch.delenv(env_key, raising=False)


class TestParseMcpCliEnabledSet:
    def test_unset_means_use_defaults(self) -> None:
        assert cli_configs.parse_mcp_cli_enabled_set() is None

    @pytest.mark.parametrize("raw", ["", "   ", " , ,"])
    def test_set_but_empty_disables_everything(
        self, monkeypatch: pytest.MonkeyPatch, raw: str
    ) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", raw)
        assert cli_configs.parse_mcp_cli_enabled_set() == set()

    def test_values_are_trimmed_and_lowercased(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", " Predictive ,GDRIVE,, dynamic_tools ")
        actual = cli_configs.parse_mcp_cli_enabled_set()
        assert actual == {"predictive", "gdrive", "dynamic_tools"}


class TestBoolFromEnvOrCli:
    def test_explicit_env_var_wins_over_cli_choice(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENABLE_JIRA_TOOLS", "FALSE")
        actual = cli_configs.bool_from_env_or_cli(
            "ENABLE_JIRA_TOOLS", "jira", "true", {"jira"}
        )
        assert actual == "false"

    def test_blank_env_var_falls_through_to_cli_choice(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENABLE_JIRA_TOOLS", "  ")
        actual = cli_configs.bool_from_env_or_cli(
            "ENABLE_JIRA_TOOLS", "jira", "false", {"jira"}
        )
        assert actual == "true"

    def test_cli_choice_absent_means_false(self) -> None:
        actual = cli_configs.bool_from_env_or_cli(
            "ENABLE_JIRA_TOOLS", "jira", "true", {"gdrive"}
        )
        assert actual == "false"

    def test_no_cli_configs_uses_default(self) -> None:
        actual = cli_configs.bool_from_env_or_cli(
            "ENABLE_JIRA_TOOLS", "jira", "true", None
        )
        assert actual == "true"


class TestToolFlagEnvVars:
    def test_one_string_entry_per_flag_in_order(self) -> None:
        actual = [entry["name"] for entry in cli_configs.tool_flag_env_vars()]
        expected = [
            env_key
            for env_key, _ in (*cli_configs.TOOL_FLAGS, *cli_configs.DYNAMIC_FLAGS)
        ]
        assert actual == expected

    def test_defaults_are_all_off(self) -> None:
        entries = cli_configs.tool_flag_env_vars()
        assert {entry["value"] for entry in entries} == {"false"}
        assert {entry["source"] for entry in entries} == {"string"}

    def test_cli_choices_turn_their_flags_on(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MCP_CLI_CONFIGS", "tavily,dynamic_prompts")
        monkeypatch.setenv("ENABLE_VDB_TOOLS", "True")

        enabled = {
            entry["name"]
            for entry in cli_configs.tool_flag_env_vars()
            if entry["value"] == "true"
        }

        assert enabled == {
            "ENABLE_TAVILY_TOOLS",
            "MCP_SERVER_REGISTER_DYNAMIC_PROMPTS_ON_STARTUP",
            "ENABLE_VDB_TOOLS",
        }
