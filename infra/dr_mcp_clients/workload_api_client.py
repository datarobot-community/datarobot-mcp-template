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

from dataclasses import dataclass, field
from typing import Any

WORKLOAD_ARTIFACT_TYPE = "mcp"
# How long a new container may take to answer before the platform calls the workload
# errored: 60 tries, 5 seconds apart. The readiness probe alone gives it the platform's
# defaults, 3 tries 10 seconds apart, and a server on a small bundle can need longer.
STARTUP_PROBE_PERIOD_SECONDS = 5
STARTUP_PROBE_FAILURE_THRESHOLD = 60


@dataclass
class ContainerImageUri:
    name: str
    primary: bool
    port: int
    image_uri: str
    environment_vars: list[dict[str, str]] = field(default_factory=list)
    # None omits the key so the image's own entrypoint is used.
    entrypoints: list[str] | None = None
    routes: list[dict[str, str]] | None = None
    readiness_probe_path: str | None = None


@dataclass
class ContainerGroupImageUri:
    containers: list[ContainerImageUri]


@dataclass
class ArtifactSpecFromImageUri:
    container_groups: list[ContainerGroupImageUri]


def _env_var_pulumi_args(entry: dict[str, str]) -> dict[str, str]:
    """Provider spelling of one env entry.

    Entries are built in REST wire form, where the credential reference is
    ``drCredentialId``; the pulumi provider names the same field
    ``credential_id``. Every other key is shared between the two.
    """
    return {
        ("credential_id" if key == "drCredentialId" else key): value
        for key, value in entry.items()
    }


@dataclass
class WorkloadArtifactSpecFromImageUri:
    name: str
    spec: ArtifactSpecFromImageUri
    type: str = WORKLOAD_ARTIFACT_TYPE

    def to_pulumi_args(self) -> dict:
        """Arguments for ``pulumi_datarobot.Artifact`` — not the REST payload.

        This spec's only consumer is the pulumi provider, which validates a
        typed snake_case spec. The camelCase REST wire format overlaps it for
        most fields, but the differences are silently fatal:
        ``drCredentialId`` is not the provider's
        ``credential_id``, so credential-backed env vars would arrive under a
        key the provider does not know and be dropped.
        """
        return {
            "name": self.name,
            "type": self.type,
            "spec": {
                "container_groups": [
                    {
                        "containers": [
                            self._container_args(container)
                            for container in group.containers
                        ]
                    }
                    for group in self.spec.container_groups
                ]
            },
        }

    @staticmethod
    def _container_args(container: ContainerImageUri) -> dict[str, Any]:
        args: dict[str, Any] = {
            "name": container.name,
            "primary": container.primary,
            "port": container.port,
            "image_uri": container.image_uri,
            "environment_vars": [
                _env_var_pulumi_args(entry) for entry in container.environment_vars
            ],
        }
        if container.entrypoints is not None:
            args["entrypoints"] = container.entrypoints
        if container.routes is not None:
            # path/auth are spelled the same on both wires. Provider releases
            # that predate route support reject the key at preview time.
            args["routes"] = container.routes
        if container.readiness_probe_path is not None:
            args["readiness_probe"] = {
                "path": container.readiness_probe_path,
                "port": container.port,
            }
            args["startup_probe"] = {
                "path": container.readiness_probe_path,
                "port": container.port,
                "period_seconds": STARTUP_PROBE_PERIOD_SECONDS,
                "failure_threshold": STARTUP_PROBE_FAILURE_THRESHOLD,
            }
        return args


def build_artifact_from_image_uri(
    *,
    artifact_name: str,
    container_name: str,
    container_port: int,
    image_uri: str,
    environment_vars: list[dict[str, str]] | None = None,
    entrypoints: list[str] | None = None,
    routes: list[dict[str, str]] | None = None,
    readiness_probe_path: str | None = None,
) -> WorkloadArtifactSpecFromImageUri:
    container = ContainerImageUri(
        name=container_name,
        primary=True,
        port=container_port,
        image_uri=image_uri,
        environment_vars=environment_vars if environment_vars is not None else [],
        entrypoints=entrypoints,
        routes=routes,
        readiness_probe_path=readiness_probe_path,
    )
    return WorkloadArtifactSpecFromImageUri(
        name=artifact_name,
        spec=ArtifactSpecFromImageUri(
            container_groups=[ContainerGroupImageUri(containers=[container])]
        ),
    )
