<p align="center">
  <a href="https://github.com/datarobot-community/datarobot-mcp-template">
    <img src="./img/datarobot-logo.avif" width="600px" alt="DataRobot Logo"/>
  </a>
</p>
<p align="center">
    <span style="font-size: 1.5em; font-weight: bold; display: block;">MCP Server Template for DataRobot</span>
</p>

<p align="center">
  <a href="https://datarobot.com">Homepage</a>
  ·
  <a href="https://docs.datarobot.com">Documentation</a>
  ·
  <a href="https://modelcontextprotocol.io/">MCP Protocol</a>
  ·
  <a href="https://docs.datarobot.com/en/docs/get-started/troubleshooting/general-help.html">Support</a>
</p>

<p align="center">
  <a href="https://app.datarobot.com/usecases/application-templates/69090966c601dbd8c8514517?referrerUrl=github">
    <img src="https://img.shields.io/badge/US-Open%20in%20a%20Codespace-%23909BF5?style=flat&labelColor=%2330373D" alt="US - Open in a Codespace">
  </a>
  <a href="https://app.eu.datarobot.com/usecases/application-templates/69090966c601dbd8c8514517?referrerUrl=github">
    <img src="https://img.shields.io/badge/EU-Open%20in%20a%20Codespace-%232BC46F?labelColor=%2330373D" alt="EU - Open in a Codespace">
  </a>
  <a href="https://app.jp.datarobot.com/usecases/application-templates/69090966c601dbd8c8514517?referrerUrl=github">
    <img src="https://img.shields.io/badge/JP-Open%20in%20a%20Codespace-%23EDA769?labelColor=%2330373D" alt="JP - Open in a Codespace">
  </a>
  <a href="https://app.jp.datarobot.com/usecases/application-templates/69090966c601dbd8c8514517?referrerUrl=github">
    <img src="https://img.shields.io/badge/JP-%E3%80%8CCodespace%20%E3%81%A7%E9%96%8B%E3%81%8F%E3%80%8D-%23EDA769?labelColor=%2330373D" alt="JP - 「Codespaceで開く」">
  </a>
  <a href="./LICENSE">
    <img src="https://img.shields.io/github/license/datarobot-community/datarobot-mcp-template" alt="License">
  </a>
  <a href="https://github.com/jlowin/fastmcp">
    <img src="https://img.shields.io/badge/FastMCP-2.12.2+-blue" alt="FastMCP">
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/python-3.11.5+-blue.svg" alt="Python">
  </a>
  <a href="https://join.slack.com/t/datarobot-community/shared_invite/zt-3uzfp8k50-SUdMqeux25ok9_5wr4okrg">
    <img src="https://img.shields.io/badge/%23applications-a?label=Slack&labelColor=30373D&color=81FBA6" alt="Slack #applications">
  </a>
</p>

This repository provides a production-ready template for building [FastMCP](https://github.com/jlowin/fastmcp) servers with DataRobot integration.
Once configured, the template results in a complete framework for creating MCP Servers to be used by agents for calling tools, prompts, and resources.
It can then be deployed as a DataRobot custom model application, enabling seamless integration with AI assistants like Cursor, Claude Desktop, and other MCP-compatible clients.

The template includes pre-built tools for common DataRobot operations, a structured approach for adding custom tools, automated deployment infrastructure, and production-ready features like OpenTelemetry tracing and dynamic tool registration.

---

# DataRobot MCP template navigation

- [Prerequisites](#prerequisites)
- [Get started](#getting-started)
- [Deployment](#deployment)
- [Documentation](#documentation)
- [Next steps](#next-steps)
- [Advanced options](#advanced-options)
- [Get help](#get-help)
- [Contributing](#contributing)
- [Additional resources](#additional-resources)
- [License](#license)

# Prerequisites

The MCP server requires you to install the following tools:

- [Python](https://www.python.org/downloads/) (3.11.5+ required for infrastructure and backend development)
- [Taskfile.dev](https://taskfile.dev/#/installation) (task runner)
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python package manager)
- [Pulumi](https://www.pulumi.com/docs/iac/download-install/) (infrastructure as code)
- [Homebrew](https://docs.brew.sh/Installation) (package manager, **macOS only**)

> **NOTE**: If you are using DataRobot codespaces, these prerequisites are already installed for you.

## DataRobot codespaces setup

When developing inside a DataRobot codespace, you must modify your codespace session environment to expose several ports.
Ports can be accessed from the **Session environment** tab, as shown below:

![](./img/codespace-ports.png)

Enable the following ports:

- 8080 (MCP server)

After enabling the ports, you will see a link next to the port to a URL where the service can be accessed when running locally in the codespace.

## Example installation commands

For the latest installation instructions for your platform, refer to the links in the [Prerequisites](#prerequisites) section.
The following sections provide example installation commands for macOS, Linux (Debian/Ubuntu/DataRobot codespaces), and Windows (PowerShell).

### macOS

```sh
brew install python
brew install go-task/tap/go-task
brew install uv
brew install pulumi/tap/pulumi
```

### Linux (Debian/Ubuntu/DataRobot codespaces)

```sh
# Python
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv
# Taskfile.dev
sh -c "$(curl --location https://taskfile.dev/install.sh)" -- -d -b ~/.local/bin
# uv
curl -Ls https://astral.sh/uv/install.sh | sh
# Pulumi
curl -fsSL https://get.pulumi.com | sh
```

### Windows (PowerShell)

```powershell
# Python
winget install --id=Python.Python.3.12 -e
# Taskfile.dev
winget install --id=Task.Task -e
# uv
winget install --id=astral-sh.uv  -e
# Pulumi
winget install pulumi
winget upgrade pulumi
# Windows Developer Tools
winget install Microsoft.VisualStudio.2022.BuildTools --force --override "--wait --passive --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 --add Microsoft.VisualStudio.Component.Windows11SDK.22621"

# For Windows 10/11, toggle Developer Mode to "On" under System > For developer to enable symbolic link
# Additionally, we use symlinks in the repo. Set
git config --global core.symlink true
# Alternatively, you can do it for just this repo by omitting the --global and running this in the repo.
```

## Optional

- [**Docker**](https://docs.docker.com/engine/install/): For containerized deployment
- [**AWS Credentials**](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-files.html): If using AWS-related features (S3 predictions or memory.)
- [**Node.js**](https://nodejs.org/en/download/): Required for Claude Desktop MCP client setup

# Get started

## Clone the repository

```bash
git clone https://github.com/datarobot-community/datarobot-mcp-template.git
cd datarobot-mcp-template
```

## Install dependencies

> **NOTE**: This installs dependencies for both the MCP application and infrastructure components.

```bash
task install
```

## Configure environment variables

Create a `.env` file in the `dr_mcp/` directory:

```bash
cd dr_mcp
vim .env # or your preferred editor
```

Copy and paste the following into the `.env` file:

```bash
# Required
DATAROBOT_API_TOKEN=[YOUR_DATAROBOT_API_KEY]
DATAROBOT_ENDPOINT=[YOUR_DATAROBOT_ENDPOINT]

# Optional: a random string for your own tools (the MCP server itself does not read it). Generate one with:
# `python -c "import os, binascii; print(binascii.hexlify(os.urandom(64)).decode('utf-8'))"`
# SESSION_SECRET_KEY=[YOUR_SESSION_SECRET_KEY]

# Optional - Server configuration
# MCP_SERVER_NAME=datarobot-mcp-server
# MCP_SERVER_PORT=8080
# MCP_SERVER_LOG_LEVEL=WARNING
# APP_LOG_LEVEL=INFO

# Optional - Dynamic tool registration
# MCP_SERVER_REGISTER_DYNAMIC_TOOLS_ON_STARTUP=false

# Optional - MCP target_type configuration
# USE_MCP_TARGET_TYPE=true  # Set to false for older environments that don't support MCP

# Optional - Dynamic prompt registration
# MCP_SERVER_REGISTER_DYNAMIC_PROMPTS_ON_STARTUP=false
```

### Add API credentials

Open the DataRobot UI to locate and copy your DataRobot API key and endpoint to your environment variables in `.env`.

> **Note**: For full details, see the [DataRobot API keys documentation](https://docs.datarobot.com/en/docs/get-started/acct-mgmt/acct-settings/api-key-mgmt.html).

1. Log in to your DataRobot account.
2. Click the user icon in the top right of the UI and select **API keys and tools**.

  <img src="./img/api-keys-tools.png" width="250" />

3. Copy your DataRobot API endpoint and paste it into the `.env` file in place of `[YOUR_DATAROBOT_ENDPOINT]`.

  <img src="./img/api-endpoint.png" width="400" />

4. Copy your DataRobot API key and paste it into the `.env` file in place of `[YOUR_DATAROBOT_API_KEY]`.

  <img src="./img/api-key.png" width="400" />

### Generate Session Secret Key (optional)

1. Generate a session secret key with Python.
`python -c "import os, binascii; print(binascii.hexlify(os.urandom(64)).decode('utf-8'))"`

2. In the `.env` file, remove the `#` in front of `SESSION_SECRET_KEY` and paste the string in place of `[YOUR_SESSION_SECRET_KEY]`.

## Run locally

From `/dr_mcp/`, start the server locally using the `task dev` command:

```bash
task dev
```

The server will start on `http://localhost:8080` with the MCP endpoint at `http://localhost:8080/mcp/`.
Once the DataRobot logo appears, the server is running properly.

<img src="./img/mcp-logo.png" width="300" />

> **Note**: When finished, press `Ctrl+C` to stop the server.

From here, you can perform some optional interactive testing on the local server using the steps in the next section. If you would like to skip straight to deploying a server, proceed to [Deployment](#deployment).

### Test your tools interactively (optional)

Once the server is running, you can immediately test your tools with an AI agent using the interactive testing mode:

From `/dr_mcp/`, run:

```bash
task test-interactive
```

This command will:
- Start the MCP server (if not already running locally)
- Start a local AI agent connected to your MCP server
- Provide an interactive chat interface to test your tools
- Show real-time debug output of MCP server operations
- Allow you to test tool implementations end-to-end prior to deployment

The interactive mode displays detailed logs showing:
- Tool registration and discovery
- Request processing and responses
- Error handling and debugging information
- Agent decision-making process

<img src="./img/interactive-testing-mode.png" width="600" alt="Interactive Testing Mode showing AI agent connected to MCP server with debug output" />

> **Note**: The interactive testing requires an internet connection for the LLM, but all tool execution happens locally through your MCP server.

### Error handling and debugging

When developing tools, you'll encounter errors that need quick resolution. The MCP server provides detailed error information to help you iterate rapidly. The `test-interactive` command displays all of these in one place for you to see as you are testing the tools:

- **Server logs** show real-time error details, including stack traces
- **Tool execution errors** are captured and displayed with context
- **Validation errors** highlight parameter issues immediately
- **Connection errors** provide clear diagnostic information

<img src="./img/mcp_error.png" width="600" alt="MCP server error display showing formatted error messages and stack traces" />

Common debugging steps:
1. Check server logs for detailed error messages
2. Verify tool parameters match expected types
3. Ensure DataRobot API credentials are valid
4. Test individual tool functions in isolation
5. Use the interactive mode to reproduce errors with real agent calls

# Deployment

Now that the local test passed, you can deploy the server to DataRobot.

**What gets deployed**

After deployment is successful, it creates the following resources:

- **Execution Environment**: Docker-based Python 3.15 environment (or uses an existing environment)
- **Custom Model**: MCP server packaged as an unstructured custom model
- **Registered Model**: Versioned model registration
- **Prediction Environment**: DataRobot Serverless platform
- **Deployment**: Active deployment with direct access endpoints

## Pulumi login

Pulumi requires a location to store the state of the application template. The easiest option is to
run:

```
pulumi login --local
```

DataRobot recommends using a shared backend like Pulumi Cloud, Ceph, Minio, S3, or Azure Blob Storage. See
[Managing Pulumi State and Backends](https://www.pulumi.com/docs/iac/concepts/state-and-backends/) for
more details. For production CI/CD information see our comprehensive
[CI/CD Guide for Application Templates](https://docs.datarobot.com/en/docs/workbench/wb-apps/app-templates/pulumi-tasks/cicd-tutorial.html).

## Deploy to DataRobot

1. Copy the `.env` file from the `dr_mcp` directory to the root directory:

```bash
cd .. # Previous steps left off in the dr_mcp directory
cp dr_mcp/.env .env
```

2. Deploy to DataRobot using Pulumi:

> **Note**: During this process, you will be prompted to provide a new stack name and your Pulumi access token.
> If prompted to perform an update, select "yes". Deployment can take several minutes to complete.

```bash

# Optional: use an existing execution environment (a platform name, an id, or your
# own environment's exact name) instead of building one from dr_mcp/Dockerfile.
# A DataRobot environment this DataRobot doesn't have builds instead; any other
# name that isn't found stops the deploy.
# export DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT="[DataRobot] Python 3 MCP"
# Optional version pin; empty uses the environment's latest version.
# export DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID=""

task deploy
```

When the deployment is complete, the process displays the MCP server details:

<img src="./img/deploy-success.png" width="600" />

### Check deployment status

To check the overall deployment status:

```bash
task infra:info
```

<img src="./img/mcp-status.png" width="600" />

### Destroy the deployment

When you are finished with the MCP server, you can destroy the deployment:

```bash
task destroy
```

## Connect to the deployed MCP server

Use the `MCP_SERVER_MCP_ENDPOINT` URL (shown in the **outputs** section in the screenshot above) to connect your MCP clients to the deployed server.

# Documentation

MCP server guides ship with the template under [`docs/datarobot-mcp/`](docs/datarobot-mcp/README.md):

| Document | Description |
|---|---|
| [Overview](docs/datarobot-mcp/README.md) | Getting started, local dev, and deployment overview |
| [MCP client setup](docs/datarobot-mcp/mcp_client_setup.md) | Configure Cursor, VS Code, and Claude Desktop |
| [Server architecture](docs/datarobot-mcp/mcp_server_architecture.md) | Project structure and configuration reference |
| [Dynamic tool registration](docs/datarobot-mcp/dynamic_tool_registration.md) | Turn DataRobot deployments into tools automatically |
| [Custom tools](docs/datarobot-mcp/custom_tools.md) | Author domain-specific tools |
| [Deployment info tools](docs/datarobot-mcp/deployment_info_tools.md) | Query deployment features and build prediction datasets |

App Framework scaffolding docs (base component, infra layout) are in [`docs/base.md`](docs/base.md).

# Next steps

- [Configure your MCP client](docs/datarobot-mcp/mcp_client_setup.md) for instructions on connecting Cursor, VSCode, or Claude Desktop.
- [Develop custom tools](docs/datarobot-mcp/custom_tools.md) for instructions on adding custom tools to the server.
- See [MCP server architecture](docs/datarobot-mcp/mcp_server_architecture.md) for a detailed overview of the server architecture.
- [Advanced options](#advanced-options) for debugging, testing, and further customization.
- Read more about [dynamic tool registration](docs/datarobot-mcp/dynamic_tool_registration.md) for instructions on automatically registering tools with the server.

# Advanced options

## MCP target type configuration

The template supports both MCP and Unstructured target types for DataRobot custom models. By default, it uses the MCP target type, but you can configure it for older environments that don't support MCP.

### Environment variable configuration

Set the `USE_MCP_TARGET_TYPE` environment variable to control the target type:

```bash
# For older environments that don't support MCP
USE_MCP_TARGET_TYPE=false task deploy
```

## Runtime parameters

Customize deployment parameters by modifying the following files:

### infra/infra/dr_mcp_user_params.py

Add your custom runtime parameters in the infrastructure:

```python
MCP_USER_RUNTIME_PARAMETERS: list[MCPRuntimeParameter] = [
    MCPRuntimeParameter(
        name="user_name",
        value=os.getenv("USER_NAME", "default-user"),
        type="string",
    ),
    # Add your custom runtime parameters here
]

# Secrets go here: each is stored as a DataRobot credential.
MCP_USER_CREDENTIAL_RUNTIME_PARAMETERS: list[MCPRuntimeParameterAPITokenCredential] = [
    MCPRuntimeParameterAPITokenCredential(
        name="billing_api_token",
        value=os.getenv("BILLING_API_TOKEN", ""),
    ),
]
```

### dr_mcp/app/core/user_config.py

Add matching fields to read runtime parameters at runtime. `DataRobotAppFrameworkBaseSettings` loads values automatically from deployment runtime parameters (`MLOPS_RUNTIME_PARAM_*`), `.env`, and `pulumi_config.json`:

```python
from typing import Optional

from datarobot.core.config import DataRobotAppFrameworkBaseSettings


class UserAppConfig(DataRobotAppFrameworkBaseSettings):
    """User-specific application configuration."""

    user_name: str = "default-user"


_user_config: Optional[UserAppConfig] = None


def get_user_config() -> UserAppConfig:
    """Get the global user configuration instance."""
    global _user_config
    if _user_config is None:
        _user_config = UserAppConfig()
    return _user_config
```

Access configuration in your app via `get_user_config()` (for example, `get_user_config().user_name`).

## The MCP server code

The server in `dr_mcp` runs on the code in [`dr_mcp/mcp_core`](dr_mcp/mcp_core/README.md): the MCP server framework and DataRobot's builtin tools (the Python package `datarobot_genai_mcp`). It is plain source inside `dr_mcp`, so it travels with every deployment and nothing has to be built.

### Extend it from your own files

Most changes don't need an edit of this code. Add tools, prompts, resources, HTTP routes and middleware from your own files in `dr_mcp/app/`, with the extension points in [Extending the server](docs/datarobot-mcp/extending_the_server.md). A template update never touches a file you add there, so it cannot conflict with one.

### Change it

When no extension point covers what you need, edit the files under `dr_mcp/mcp_core/src`. A local run uses your change at once, and a Docker build or a DataRobot deployment carries the folder as it is. The folder has its own lint settings:

```bash
task dr_mcp:lint-core
```

The template's own tests of this code are not copied into projects made from it, so cover a change there with a test of your own.

If you change this code, you maintain your changes. A later template update merges with them, and conflicts only where you and the template changed the same lines. [Extending the server](docs/datarobot-mcp/extending_the_server.md#when-you-need-to-change-the-servers-code) lists what keeps those cases rare.

### How each run finds it

| Where it runs | How it gets the code |
|---|---|
| Your machine | `uv sync` in `dr_mcp` puts the folder on the import path, so an edit takes effect at once |
| Docker image, workload | The folder is copied in, and `start_server.sh` puts `mcp_core/src` on the Python path |
| Custom model (serverless) | A custom model holds at most 100 files, so `pulumi up` packs `mcp_core/src` into one file, `mcp_core.zip`, and `start_server.sh` unpacks it before it starts the server |

The code is never installed, anywhere: `dr_mcp/pyproject.toml` declares it `package = false`, so `uv sync` installs what the code needs and nothing else. An install step therefore needs only `pyproject.toml` and `uv.lock`, which is all DataRobot's own workload build has. On the "[DataRobot] Python 3 MCP" execution environment, the app syncs its own `uv.lock` into the image's packages: at each start for a custom model, and when the image is built for a Workload. When the image already holds the versions the lock asks for, the sync installs nothing and the server starts without reaching a package index. When it does not, as with an older version of the environment, the sync downloads the difference, at each start for a custom model, and needs a reachable package index. A cluster with no package index needs a version of the environment whose packages match the app's `uv.lock`.

## Updating an existing project

A project made from an earlier version of this template needs a few changes when it takes this one, because the server now runs on FastMCP 4, the MCP SDK 2 and the code in `dr_mcp/mcp_core`. The steps are in [Upgrading an older project](docs/datarobot-mcp/upgrading.md). Your own tool files must import `dr_mcp_tool` from `datarobot_genai_mcp.drmcp` and `ToolResult` from `fastmcp.tools`: a file that still has the old imports stops the server at start and names the line to change. Two changes are easy to miss, because nothing fails until a tool is called. Deployment tools now act as the caller, so each caller needs their own access to the deployment. And the server no longer reads the `X-DataRobot-Authorization-Context` header: the Jira, Confluence, Google Drive and Microsoft Graph tools take the user's token only from `x-datarobot-<provider>-access-token`.

An update merges the template's changes with yours, and conflicts only in a file that both changed. A project that added a package of its own conflicts in `dr_mcp/pyproject.toml` and `dr_mcp/uv.lock`; the same page has the steps that settle those two.

### A project that stays on the old version

A project made from template 11.14 or older, or from MCP component 0.0.89 or older, needs Python below 3.14 and takes the `datarobot_genai` library from the "[DataRobot] Python 3 MCP" execution environment. Versions of that environment built since November 2026 run a newer Python, and from this release they hold third-party packages only. An older project cannot start on them: its deployment fails at start with `ModuleNotFoundError` in the logs (`No module named 'requests'`, or `No module named 'datarobot_genai'`).

This happens when such a project is deployed again after your DataRobot received a new version of the environment, and its `.env` names the environment with no version, or with a version your DataRobot does not have. Both mean "use the latest".

Update the project (the section above), or keep it on a version it can run on. Set this in the project's `.env`, then run `task deploy`:

```bash
DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT_VERSION_ID=6ae27d1900087a4d6a00326a
```

Use the newest of these versions that your DataRobot has. A project made from template 11.14 (MCP component 0.0.89) was started on both:

| Version ID | Built | Python |
|---|---|---|
| `6ae27d1900087a4d6a00326a` | 29 October 2026 | 3.13 |
| `6abfc7360076b84431000469` | 2 October 2026 | 3.12 (the default the `dr` CLI offers in 11.14) |

If your DataRobot has neither, the deploy prints `not found ...; using latest`. List the versions it has, and pin the newest one created before 2 November 2026:

```bash
curl -s -H "Authorization: Bearer $DATAROBOT_API_TOKEN" \
  "$DATAROBOT_ENDPOINT/executionEnvironments/6a871a01922a6a76e1a23647/versions/" \
  | python3 -c 'import json, sys; [print(v["id"], v["created"][:10]) for v in json.load(sys.stdin)["data"]]'
```

A pinned project gets no security fixes from newer versions of the environment, so plan the update.

## Debugging

### Check logs

**Server logs** (local development):

- Logs print to console where you ran `task dev`
- Control verbosity with `MCP_SERVER_LOG_LEVEL` and `APP_LOG_LEVEL`

**MCP Client logs**:

- **Cursor**: View "MCP Logs" in the Output panel (View → Output → MCP Logs)
- **Claude Desktop**: Check `~/Library/Logs/Claude/mcp*.log`
- **VSCode**: Check the Output panel for MCP-related logs

### Common issues

<details>
<summary>Server won't start - "Address already in use"</summary>

Another process is using port 8080. Either kill that process or change the port:

```bash
cd dr_mcp
export MCP_SERVER_PORT=8081
task dev
```

</details>

<details>
<summary>Client can't connect - "Connection refused"</summary>

1. Verify server is running: `curl http://localhost:8080/`
2. Check firewall settings
3. Verify the URL in your client config matches the server

</details>

<details>
<summary>An older project fails at start - "No module named 'requests'" or "No module named 'datarobot_genai'"</summary>

The project was made from template 11.14 or older, or from MCP component 0.0.89 or older, and was deployed on a version of the "[DataRobot] Python 3 MCP" execution environment that is too new for it. Update the project, or pin an environment version it can run on: see [A project that stays on the old version](#a-project-that-stays-on-the-old-version).

</details>

<details>
<summary>The DataRobot installation has no <code>executionEnvironments</code> API</summary>

A deployment as a custom model, and a Workload built on an execution environment, both need that API: the deploy stops with DataRobot's error when a lookup or a build there fails. Deploy a Workload built from the app's own Dockerfile instead, which never calls it:

```bash
export ENABLE_MCP_ON_WORKLOAD_API=true
# The default. Do not set it to "none": that builds on an execution environment.
export MCP_WORKLOAD_DOCKERFILE_PATH=Dockerfile
# Leave DATAROBOT_DEFAULT_MCP_EXECUTION_ENVIRONMENT unset.
```

A Workload from a prebuilt image (`MCP_WORKLOAD_IMAGE_URI`) does not call it either.

</details>

<details>
<summary>Tools not showing up in client</summary>

1. Check server logs for tool registration errors
2. Verify your tools have proper docstrings and type hints
3. Restart the MCP client after server changes

</details>

# Get help

If you encounter issues or have questions:

- **Check Documentation**: Review the guides in [`docs/datarobot-mcp/`](docs/datarobot-mcp/README.md)
- **FastMCP Documentation**: [GitHub Repository](https://github.com/jlowin/fastmcp)
- **MCP Protocol**: [Model Context Protocol Specification](https://modelcontextprotocol.io/)
- **DataRobot Support**: [Contact Support](https://docs.datarobot.com/en/docs/get-started/troubleshooting/general-help.html)
- **Open an Issue**: [GitHub Issues](https://github.com/datarobot-community/datarobot-mcp-template/issues)
- **Security Issues**: Email oss-community-management@datarobot.com

# Contributions

DataRobot welcomes contributions. Please see [CONTRIBUTING.md](./CONTRIBUTING.md) for detailed guidelines.

## Quick contribution guide

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Make your changes following our code standards
4. Run tests: `cd dr_mcp && task test`
5. Run linters: `cd dr_mcp && task lint`
6. Commit with proper license headers
7. Push and create a pull request

## Code standards

- All source and test files must include the Apache 2.0 license header
- Imports must be at the top of files (never inside functions)
- Follow RESTful principles for API endpoints
- Make minimal, focused changes - only modify files necessary for your feature
- Use type hints and comprehensive docstrings
- Write tests for new functionality

# Additional resources

- [FastMCP documentation](https://github.com/jlowin/fastmcp)
- [Model context protocol specification](https://modelcontextprotocol.io/)
- [DataRobot API documentation](https://docs.datarobot.com/)
- [DataRobot Python client](https://datarobot-public-api-client.readthedocs-hosted.com/)
- [Pulumi documentation](https://www.pulumi.com/docs/)
- [OpenTelemetry Python](https://opentelemetry.io/docs/instrumentation/python/)

# License

This project is licensed under the Apache License 2.0 - see [LICENSE](./LICENSE) for details.

Copyright 2025 DataRobot, Inc.

---

<p align="center">
  <strong>Built with ❤️ by DataRobot</strong>
</p>
