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

"""Shared MCP execution environment provisioning for deployment and workload paths."""

from __future__ import annotations

import os
import re

import datarobot as dr
import pulumi
import pulumi_datarobot
from datarobot_pulumi_utils.pulumi import resolve_execution_environment_version
from datarobot_pulumi_utils.schema.exec_envs import (
    RuntimeEnvironment,
    RuntimeEnvironments,
)

from .. import project_dir
from .mcp_bundle import ensure_docker_build_context_files

DEFAULT_EXECUTION_ENVIRONMENT = "Python 3 MCP"
# Built from the class because datarobot-pulumi-utils 0.1.8 has no PYTHON_3_MCP member.
PYTHON_3_MCP = RuntimeEnvironment(name="[DataRobot] Python 3 MCP")
# Canonical DataRobot environments. DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT names
# one exactly ("Python 3 MCP" or "[DataRobot] Python 3 MCP"), or holds one in a value
# that is no environment's own name. When the one named is not installed on this
# DataRobot (an older or air-gapped installation without the Python 3 MCP
# environment), the environment is built from the app's Dockerfile instead, as when
# the variable is empty: nothing is pulled. Any other name that is not found stops
# the deploy (ExecutionEnvironmentNotFoundError): a typo must not start a build.
CANONICAL_EXECUTION_ENVIRONMENTS = {
    "Python 3.11 GenAI Agents": RuntimeEnvironments.PYTHON_311_GENAI_AGENTS.value,
    DEFAULT_EXECUTION_ENVIRONMENT: PYTHON_3_MCP,
}
DATAROBOT_NAME_PREFIX = "[DataRobot] "
ENVIRONMENT_SETTING = "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT"
_DATAROBOT_ID = re.compile(r"[a-f0-9]{24}")


class ExecutionEnvironmentMissingError(ValueError):
    """A DataRobot environment named in the setting is not installed on this DataRobot."""


class ExecutionEnvironmentNotFoundError(ValueError):
    """The setting names no DataRobot environment, and no environment has that name."""


# Execution environment env vars (see .env.template):
#
# DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT
#   Selects an existing EE to reuse: a platform name, a 24-hex id, or the EE's own
#   exact name. Skips the Docker build. A platform name this DataRobot lacks builds
#   from the Dockerfile; any other name that is not found stops the deploy.
#
# DATAROBOT_MCP_EXECUTION_ENVIRONMENT_NAME
#   Only when DEFAULT is empty: names a new EE built from scratch from the app
#   Dockerfile. Optional — default is [{pulumi stack}] [{app name}]. Component
#   CI sets a stable name so ephemeral per-run stacks import/update one shared EE
#   (retain_on_delete) instead of creating a duplicate on every workflow run.


def _find_execution_environment_id_by_name(name: str) -> str | None:
    """Return the DataRobot id for a custom EE with an exact name match."""
    # search_for narrows server-side; the comprehension keeps only exact matches.
    matches = [
        environment
        for environment in dr.ExecutionEnvironment.list(search_for=name)
        if environment.name == name
    ]
    if not matches:
        return None
    if len(matches) > 1:
        pulumi.warn(
            f"Found {len(matches)} execution environments named {name!r}; "
            "using the most recently created."
        )
        # The SDK keeps the API's "created" as created_at (ISO 8601, sorts as text).
        matches.sort(key=lambda environment: environment.created_at or "", reverse=True)
    return matches[0].id


def _canonical_environment(
    requested: str, *, exact: bool
) -> tuple[str, RuntimeEnvironment] | None:
    """The canonical environment ``requested`` names exactly, or holds anywhere."""
    for name, runtime_environment in CANONICAL_EXECUTION_ENVIRONMENTS.items():
        if exact:
            matched = requested in (name, DATAROBOT_NAME_PREFIX + name)
        else:
            matched = name in requested
        if matched:
            return name, runtime_environment
    return None


def _resolve_canonical_execution_environment_id(
    name: str, runtime_environment: RuntimeEnvironment
) -> str:
    """Return the id of a canonical environment.

    Raises ``ExecutionEnvironmentMissingError`` when this DataRobot answered and has
    no environment of that name. A lookup that failed (a timeout, a rejected key) is
    raised as it is: it must stop the run, not start a build.
    """
    try:
        execution_environment_id = runtime_environment.id
    except ValueError as error:
        # RuntimeEnvironment.id wraps every failure in a ValueError; only its "no
        # such name in the list" case (StopIteration) means "not installed".
        if not isinstance(error.__cause__, StopIteration):
            raise
        raise ExecutionEnvironmentMissingError(
            f"No execution environment for {name} exists on this DataRobot installation."
        ) from None
    pulumi.info(f"Using DataRobot execution environment: {runtime_environment.name}.")
    return execution_environment_id


def _resolve_execution_environment_id(requested: str) -> str:
    """Return the id ``requested`` stands for, trying in order: a canonical name, a
    24-hex id, an environment's own exact name, a value that holds a canonical name.

    Raises ``ExecutionEnvironmentMissingError`` when a canonical environment it names
    is not installed, and ``ExecutionEnvironmentNotFoundError`` when it names no
    canonical environment and no environment has that name.
    """
    canonical = _canonical_environment(requested, exact=True)
    if canonical:
        return _resolve_canonical_execution_environment_id(*canonical)
    # An id typed in upper case is still an id: it goes to DataRobot as written, as it
    # did before names were searched, and is never looked up as a name.
    if _DATAROBOT_ID.fullmatch(requested.lower()):
        return requested
    own_id = _find_execution_environment_id_by_name(requested)
    if own_id:
        pulumi.info(f"Using execution environment {requested!r}.")
        return own_id
    canonical = _canonical_environment(requested, exact=False)
    if canonical:
        return _resolve_canonical_execution_environment_id(*canonical)
    raise ExecutionEnvironmentNotFoundError(
        f"{ENVIRONMENT_SETTING}={requested!r}: no execution environment of that name "
        "exists on this DataRobot installation. Fix the name (it must match the "
        "environment's name exactly), set the environment's 24-character id instead, "
        f"or leave {ENVIRONMENT_SETTING} empty to build the environment from the "
        "app's Dockerfile."
    )


def provision_mcp_execution_environment(
    mcp_server_asset_name: str,
    *,
    resource_name_suffix: str = "",
) -> pulumi_datarobot.ExecutionEnvironment:
    """
    Mirror datarobot-serverless execution environment selection:

    - ``DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT`` set → reference an existing EE
      by platform name, ID or its own exact name (skip Docker build entirely).
    - unset, or a DataRobot environment that this DataRobot doesn't have → build a
      new EE from the ``dr_mcp`` app root via Pulumi. Any other name that is not
      found stops the deploy.
      ``DATAROBOT_MCP_EXECUTION_ENVIRONMENT_NAME`` optionally sets the *name* of that
      new EE (not the same as DEFAULT, which selects an existing EE instead of building).
    """
    resource_label = (
        mcp_server_asset_name + resource_name_suffix + " Execution Environment"
    )
    _dr_exec_env = os.environ.get(ENVIRONMENT_SETTING, "").strip()

    execution_environment_id: str | None = None
    if _dr_exec_env:
        try:
            execution_environment_id = _resolve_execution_environment_id(_dr_exec_env)
        except ExecutionEnvironmentMissingError as missing:
            pulumi.warn(
                f"{missing} Building the execution environment from the app's "
                "Dockerfile instead."
            )

    if execution_environment_id:
        execution_environment_version_id = resolve_execution_environment_version(
            execution_environment_id,
            "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
        )

        pulumi.info(
            "Using existing execution environment: "
            + execution_environment_id
            + " Version ID: "
            + str(execution_environment_version_id)
        )

        return pulumi_datarobot.ExecutionEnvironment.get(
            id=execution_environment_id,
            version_id=execution_environment_version_id,
            resource_name=resource_label,
        )

    deployments_path = project_dir.parent / "dr_mcp"
    ensure_docker_build_context_files(deployments_path)
    pulumi.info("Using app directory as Docker build context for execution environment")
    # Bound to a local so the line length does not depend on the app name this
    # template was rendered with (see the note in workload.py).
    docker_context_path = deployments_path
    ee_name_override = os.environ.get(
        "DATAROBOT_MCP_EXECUTION_ENVIRONMENT_NAME", ""
    ).strip()
    ee_name = ee_name_override or (mcp_server_asset_name + resource_name_suffix)
    existing_id: str | None = None
    if ee_name_override:
        pulumi.info("Using execution environment name override: " + ee_name_override)
        existing_id = _find_execution_environment_id_by_name(ee_name)
        if existing_id:
            pulumi.info(
                "Importing existing execution environment: "
                + existing_id
                + " (shared name "
                + ee_name
                + ")"
            )
    resource_opts = pulumi.ResourceOptions(
        retain_on_delete=bool(ee_name_override),
    )
    if existing_id:
        resource_opts = pulumi.ResourceOptions(
            import_=existing_id,
            retain_on_delete=True,
        )
    return pulumi_datarobot.ExecutionEnvironment(
        resource_name=resource_label,
        name=ee_name,
        description="Execution environment for MCP server",
        programming_language="python",
        use_cases=["customModel"],
        docker_context_path=str(docker_context_path),
        opts=resource_opts,
    )
