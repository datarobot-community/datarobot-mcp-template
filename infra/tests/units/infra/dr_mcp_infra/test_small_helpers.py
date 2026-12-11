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

"""Build-dir naming, EE lookup by name and provider output."""

import importlib
from pathlib import Path
from unittest.mock import MagicMock

import datarobot
import pulumi
import pytest

# The app name from this test's folder (<app>_infra), so the test holds for any app name.
APP_NAME = Path(__file__).resolve().parent.name.removesuffix("_infra")
mcp_bundle = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_bundle")
mcp_ee = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_execution_environment")
mcp_utils = importlib.import_module(f"infra.{APP_NAME}_infra.mcp_utils")


class TestWorkloadBuildDir:
    def test_unsafe_characters_in_the_asset_name_become_dashes(
        self, tmp_path: Path
    ) -> None:
        bundler = mcp_bundle.FileBundler(
            deployment_app_abs_path=tmp_path / "app", project_dir_abs_path=tmp_path
        )

        actual = bundler.get_workload_build_dir_abs_path(
            ".build", "[my stack] [app_1.x]"
        )

        assert actual == tmp_path / ".build" / "-my-stack---app_1.x-"


class TestFindExecutionEnvironmentIdByName:
    def test_none_when_no_exact_match(self, monkeypatch: pytest.MonkeyPatch) -> None:
        near_miss = datarobot.ExecutionEnvironment.from_server_data(
            {"id": "ee-1", "name": "shared-ee-copy"}
        )
        listing = MagicMock(return_value=[near_miss])
        monkeypatch.setattr(datarobot.ExecutionEnvironment, "list", listing)

        actual = mcp_ee._find_execution_environment_id_by_name("shared-ee")

        assert actual is None
        listing.assert_called_once_with(search_for="shared-ee")

    def test_newest_wins_among_duplicates_with_a_warning(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # SDK objects, as the API returns them: the newest is listed last, and the
        # SDK keeps the API's "created" as created_at.
        environments = [
            datarobot.ExecutionEnvironment.from_server_data(
                {"id": env_id, "name": "shared-ee", **created}
            )
            for env_id, created in (
                ("ee-old", {"created": "2026-01-01T00:00:00Z"}),
                ("ee-undated", {}),
                ("ee-new", {"created": "2026-06-01T00:00:00Z"}),
            )
        ]
        monkeypatch.setattr(
            datarobot.ExecutionEnvironment, "list", MagicMock(return_value=environments)
        )
        warn = MagicMock()
        monkeypatch.setattr(pulumi, "warn", warn)

        actual = mcp_ee._find_execution_environment_id_by_name("shared-ee")

        assert actual == "ee-new"
        warn.assert_called_once()
        assert "using the most recently created" in warn.call_args.args[0]
        assert "Found 3 execution environments" in warn.call_args.args[0]


class TestInfraProviderOutput:
    def test_to_dict_exposes_every_field_the_stack_reads(self) -> None:
        output = mcp_utils.InfraProviderOutput(
            execution_environment=None,
            deployment=None,
            mcp_server_mcp_endpoint="https://example.com/mcp",
            mcp_server_base_endpoint="https://example.com/",
            mcp_custom_model_runtime_parameters=[],
        )

        assert output.to_dict() == {
            "execution_environment": None,
            "deployment": None,
            "mcp_server_mcp_endpoint": "https://example.com/mcp",
            "mcp_server_base_endpoint": "https://example.com/",
            "mcp_custom_model_runtime_parameters": [],
        }
