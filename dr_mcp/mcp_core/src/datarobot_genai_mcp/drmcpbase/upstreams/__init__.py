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

"""Tool results for a token broker's refusals (:class:`TokenRefusalMiddleware`)."""

from datarobot_genai_mcp.drmcpbase.upstreams.consent import TokenRefusalMiddleware
from datarobot_genai_mcp.drmcpbase.upstreams.results import tool_error_result

__all__ = [
    "TokenRefusalMiddleware",
    "tool_error_result",
]
