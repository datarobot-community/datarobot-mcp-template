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

"""The dr CLI's tool choices, infra's flags and the MCP server's options stay in step."""

import importlib
from pathlib import Path

import yaml

# The app name from this test's folder (<app>_infra), so the test holds for any app name.
APP_NAME = Path(__file__).resolve().parent.name.removesuffix("_infra")
_cli_configs = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_cli_configs")
DYNAMIC_FLAGS = _cli_configs.DYNAMIC_FLAGS
TOOL_FLAGS = _cli_configs.TOOL_FLAGS

REPO_ROOT = Path(__file__).resolve().parents[5]
CLI_YAML = REPO_ROOT / ".datarobot" / "cli" / f"{APP_NAME}.yaml"
# Options that configure auth rather than turning a server feature on.
NON_FEATURE_OPTIONS = {"config_auth"}


def _cli_tool_options() -> set[str]:
    root = yaml.safe_load(CLI_YAML.read_text())["root"]
    (enabled_tools,) = [q for q in root if q.get("key") == "enabled_tools"]
    return {o["value"] for o in enabled_tools["options"]} - NON_FEATURE_OPTIONS


def test_every_cli_choice_reaches_the_deployment() -> None:
    # GIVEN the choices `dr` offers and the flags infra hands the deployment
    infra_options = {opt for _, opt in (*TOOL_FLAGS, *DYNAMIC_FLAGS)}

    # THEN each choice is passed on, and infra passes nothing the CLI can't set
    assert _cli_tool_options() == infra_options


def test_tool_flags_follow_the_servers_env_names() -> None:
    # The server reads ENABLE_<OPTION>_TOOLS for each tool option.
    for env_key, option in TOOL_FLAGS:
        assert env_key == f"ENABLE_{option.upper()}_TOOLS"
