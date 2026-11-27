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
# Canonical DataRobot environments, matched by substring against
# DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT. Each name lists the environments to try
# in order; the default falls back to the 3.11 environment on DataRobot installations
# that do not have the Python 3 MCP environment yet.
CANONICAL_EXECUTION_ENVIRONMENTS = {
    "Python 3.11 GenAI Agents": [RuntimeEnvironments.PYTHON_311_GENAI_AGENTS.value],
    DEFAULT_EXECUTION_ENVIRONMENT: [
        PYTHON_3_MCP,
        RuntimeEnvironments.PYTHON_311_GENAI_AGENTS.value,
    ],
}

# Execution environment env vars (see .env.template and fixtures/e2e/use-cases.yaml):
#
# DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT
#   Selects an existing EE to reuse (ID or platform name). Skips the Docker build.
#
# DATAROBOT_MCP_EXECUTION_ENVIRONMENT_NAME
#   Only when DEFAULT is empty: names a new EE built from scratch from the app
#   Dockerfile. Optional — default is [{pulumi stack}] [{app name}]. Component
#   CI sets a stable name so ephemeral per-run stacks import/update one shared EE
#   (retain_on_delete) instead of creating a duplicate on every workflow run.


def _find_execution_environment_id_by_name(name: str) -> str | None:
    """Return the DataRobot id for a custom EE with an exact name match."""
    import datarobot as dr

    # search_for narrows server-side; the comprehension keeps only exact matches.
    matches = [
        environment
        for environment in dr.ExecutionEnvironment.list(search_for=name)
        if getattr(environment, "name", None) == name
    ]
    if not matches:
        return None
    if len(matches) > 1:
        pulumi.warn(
            "Found "
            + str(len(matches))
            + " execution environments named "
            + repr(name)
            + "; importing the most recently created"
        )
        matches.sort(
            key=lambda environment: getattr(environment, "created", "") or "",
            reverse=True,
        )
    return matches[0].id


def _resolve_canonical_execution_environment_id(
    requested: str,
) -> tuple[str, bool] | None:
    """Return ``(id, fell_back)`` for the first available environment behind the
    canonical name in ``requested``, or None when it names no canonical environment.
    ``fell_back`` is True when an environment later in the list was used.

    Each lookup is a live API call, so an environment missing from this DataRobot
    installation is skipped and the next one in the list is tried.
    """
    for name, runtime_environments in CANONICAL_EXECUTION_ENVIRONMENTS.items():
        if name not in requested:
            continue
        for position, runtime_environment in enumerate(runtime_environments):
            try:
                execution_environment_id = runtime_environment.id
            except ValueError:
                pulumi.info(
                    f"Execution environment {runtime_environment.name} not found "
                    "on this DataRobot installation."
                )
                continue
            pulumi.info(
                f"Using DataRobot execution environment: {runtime_environment.name}."
            )
            return execution_environment_id, position > 0
        raise ValueError(
            f"No execution environment for {name} exists on this DataRobot installation."
        )
    return None


def provision_mcp_execution_environment(
    mcp_server_asset_name: str,
    *,
    resource_name_suffix: str = "",
) -> pulumi_datarobot.ExecutionEnvironment:
    """
    Mirror datarobot-serverless execution environment selection:

    - ``DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT`` set → reference an existing EE
      by ID or platform name (skip Docker build entirely).
    - unset → build a new EE from the ``dr_mcp`` app root via Pulumi.
      ``DATAROBOT_MCP_EXECUTION_ENVIRONMENT_NAME`` optionally sets the *name* of that
      new EE (not the same as DEFAULT, which selects an existing EE instead of building).
    """
    resource_label = (
        mcp_server_asset_name + resource_name_suffix + " Execution Environment"
    )
    _dr_exec_env = os.environ.get(
        "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT", ""
    ).strip()

    if len(_dr_exec_env) > 0:
        execution_environment_id, fell_back = (
            _resolve_canonical_execution_environment_id(_dr_exec_env)
            or (_dr_exec_env, False)
        )

        # A version pin belongs to the environment it was taken from, so it does not
        # apply to a fallback environment: use its latest version.
        execution_environment_version_id = (
            None
            if fell_back
            else resolve_execution_environment_version(
                execution_environment_id,
                "DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID",
            )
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
