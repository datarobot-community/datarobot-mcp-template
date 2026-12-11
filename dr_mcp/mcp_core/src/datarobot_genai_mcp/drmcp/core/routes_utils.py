# Copyright 2025 DataRobot, Inc.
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

from starlette.types import ASGIApp
from starlette.types import Receive
from starlette.types import Scope
from starlette.types import Send

from .config import get_config


def prefix_mount_path(endpoint: str) -> str:
    config = get_config()
    mount_path = config.mount_path

    if mount_path == "/":
        return endpoint

    if mount_path.endswith("/"):
        mount_path = mount_path[:-1]

    if not endpoint.startswith("/"):
        endpoint = "/" + endpoint
    return mount_path + endpoint


class MountPathOptional:
    """Serve a request that arrives without the URL_PREFIX as if it carried it.

    DataRobot sets URL_PREFIX for the server, but not every way in keeps it on the
    request: a custom model receives requests with the prefix, a workload receives them
    without it, and a readiness probe asks the container itself at ``/``. Every route is
    registered under the prefix, so a path without it is given it here.

    Install it **outermost**: middleware that keys off the request path has to see the
    path the router routes.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") == "http" and isinstance(scope.get("path"), str):
            # "" when the server is mounted at the root.
            prefix = prefix_mount_path("/").rstrip("/")
            path: str = scope["path"]
            if prefix and path != prefix and not path.startswith(prefix + "/"):
                raw = scope.get("raw_path")
                raw_path = prefix.encode("utf-8") + (
                    raw if isinstance(raw, bytes) else path.encode("utf-8")
                )
                scope = dict(scope, path=prefix + path, raw_path=raw_path)
        await self._app(scope, receive, send)
