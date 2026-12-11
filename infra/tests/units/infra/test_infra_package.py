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
"""The infra package's own top-level code: the shared use case and what it exports.

That file comes from the base component, not from the MCP component, so these tests
stay here and are not carried into the MCP component's template.
"""

import importlib.util
from types import ModuleType
from unittest.mock import MagicMock

import datarobot_pulumi_utils.pulumi
import pulumi
import pulumi_datarobot
import pytest

import infra


class TestUseCase:
    @pytest.fixture
    def stubs(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
        stubs = {
            "use_case_cls": MagicMock(),
            "export": MagicMock(),
            "output": MagicMock(),
        }
        monkeypatch.setattr(pulumi_datarobot, "UseCase", stubs["use_case_cls"])
        monkeypatch.setattr(datarobot_pulumi_utils.pulumi, "export", stubs["export"])
        monkeypatch.setattr(pulumi, "Output", stubs["output"])
        monkeypatch.setattr(pulumi, "info", MagicMock())
        monkeypatch.delenv("DATAROBOT_DEFAULT_USE_CASE", raising=False)
        monkeypatch.delenv("DATAROBOT_ENDPOINT", raising=False)
        return stubs

    @staticmethod
    def load_fresh() -> ModuleType:
        """Run the package's top-level code again as a separate module."""
        spec = importlib.util.spec_from_file_location(
            "_fresh_infra_package", infra.__file__
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_creates_a_use_case_by_default(self, stubs: dict[str, MagicMock]) -> None:
        module = self.load_fresh()

        stubs["use_case_cls"].assert_called_once()
        stubs["use_case_cls"].get.assert_not_called()
        assert module.use_case is stubs["use_case_cls"].return_value

    def test_reuses_an_existing_use_case(
        self, monkeypatch: pytest.MonkeyPatch, stubs: dict[str, MagicMock]
    ) -> None:
        monkeypatch.setenv("DATAROBOT_DEFAULT_USE_CASE", "uc-123")

        module = self.load_fresh()

        stubs["use_case_cls"].get.assert_called_once()
        assert stubs["use_case_cls"].get.call_args.kwargs["id"] == "uc-123"
        stubs["use_case_cls"].assert_not_called()
        assert module.use_case is stubs["use_case_cls"].get.return_value

    def test_otel_endpoint_drops_the_api_suffix(
        self, monkeypatch: pytest.MonkeyPatch, stubs: dict[str, MagicMock]
    ) -> None:
        monkeypatch.setenv("DATAROBOT_ENDPOINT", "https://app.example.com/api/v2/")

        self.load_fresh()

        stubs["export"].assert_any_call(
            "OTEL_EXPORTER_OTLP_ENDPOINT", "https://app.example.com/otel"
        )
