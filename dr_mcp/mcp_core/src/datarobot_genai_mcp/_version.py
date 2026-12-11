# Copyright 2025 DataRobot, Inc. and its affiliates.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The version of this code.

It is written here, not read from installed package metadata, because a deployment
imports the source without installing it. Keep it equal to ``version`` in
``pyproject.toml``, which the published package is built from: a test and the
Shared Code Version check fail when the two differ.
"""

__version__ = "0.1.1"
