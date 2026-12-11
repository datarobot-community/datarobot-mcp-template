# DataRobot packaged MCP server

The packaged server serves DataRobot's own tools to any Model Context Protocol (MCP) client. It
is the `datarobot-mcp` command, installed with `datarobot-genai-mcp[drmcp-builtin]`, and it carries
every DataRobot tool family:

- Predictive modeling: datasets and the catalog, modeling, predictions, and deployments
- Files
- Vector databases
- Use cases
- DataRobot documentation search
- Workloads, off until you turn them on

It carries no connector tools, such as Jira, Confluence, Google Drive, Microsoft Graph, Tavily,
or Perplexity. It can also serve the DataRobot tool deployments and Prompt Management prompts
the user can access. Those two and the Workload API tools are off until you turn them on; see
[Configure the server](#configure-the-server). The Workload API tools are off because the
Workload API serves only users with a GenAI Builder or Agentic Builder seat license.

Use it in one of two ways:

- **On your machine.** An MCP client such as Claude Code or Cursor starts `datarobot-mcp` and
  talks to it over standard input and output (stdio). One process serves one user, with one
  credential.
- **Inside a team MCP server.** A server built with `create_mcp_server()` mounts the same tools
  in-process. Each tool call then uses the calling user's credential.

## Before you start

The commands on this page use `uvx`, which is part of [uv](https://docs.astral.sh/uv/), and
`git`. `uvx` fetches the packaged server from the template's repository and runs it in an
environment of its own, so nothing else is installed by hand. Python isn't needed either: uv
downloads one when the machine has no suitable version.

The following steps are for macOS and Linux:

1. Install uv:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   On macOS, `brew install uv` installs it too.
   [Installing uv](https://docs.astral.sh/uv/getting-started/installation/) lists the other ways.

2. Install git, unless `git --version` already prints a version. On macOS, run
   `xcode-select --install` or `brew install git`. On Linux, use the distribution's package
   manager, for example `sudo apt-get install git`.

3. Open a new terminal and check that both commands are found:

   ```bash
   uvx --version
   git --version
   ```

   The commands on this page need uv 0.5.31 or newer. To update an older one, run
   `uv self update`, or `brew upgrade uv` when Homebrew installed it.

### When a client can't find `uvx`

An MCP client that isn't started from a terminal, such as Claude Desktop, may not search the
same folders as your terminal. If the client reports that the `uvx` command wasn't found, give
it the full path as the `command`. To print the path, run:

```bash
which uvx
```

The installer in step 1 puts `uvx` in `~/.local/bin`, and Homebrew puts it in its own `bin`
folder. Write the path in full in the configuration, for example
`"command": "/Users/<name>/.local/bin/uvx"`.

### Run it without uv

The packaged server also installs with `pip`, into Python 3.11.5 to 3.15. It still needs `git`:

```bash
python3 -m venv ~/.venvs/datarobot-mcp
~/.venvs/datarobot-mcp/bin/pip install "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core"
```

The command is then `~/.venvs/datarobot-mcp/bin/datarobot-mcp`. Use it wherever this page shows
`uvx "..."`. In a client configuration, its full path is the `command`, and the address is
left out of the arguments. Unlike `uvx`, this installation
stays on the release it took: to take a newer one, run the `pip install` command again with
`--force-reinstall`.

## Run the packaged server

The packaged server runs from `uvx` without a separate install step. The package isn't on PyPI: `uvx` installs it straight from the public [MCP template](https://github.com/datarobot-community/datarobot-mcp-template), where the code lives as source, which is why it needs `git`. Set a DataRobot credential
and the endpoint, then start it:

```bash
export DATAROBOT_API_TOKEN=<apiKey>
export DATAROBOT_ENDPOINT=https://app.datarobot.com/api/v2
uvx "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core"
```

Replace `<apiKey>` with a DataRobot API key. An MCP client normally runs this command itself; see
[Connect an MCP client](#connect-an-mcp-client).

### The first start

The first start downloads the packaged server and its libraries, which takes from half a
minute to a few minutes, depending on the connection. The first time the server then loads
those libraries is slow too: 20 to 30 seconds on one machine, against about 5 for every start
after it.

An MCP client waits a limited time for a server to start. Claude Code waits 30 seconds, or the
number of milliseconds in `MCP_TIMEOUT`. So before you add the packaged server to a client, run
the command once in a terminal, with `--check` at the end:

```bash
uvx "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core" --check
```

The check serves nothing. It downloads and loads what a start needs, asks DataRobot whether it
accepts the credential, prints both results, and exits:

```text
DataRobot: https://app.datarobot.com/api/v2 accepted the credential from DATAROBOT_API_TOKEN.
Tools: 52 loaded.
```

With no credential set, the check says that DataRobot was not checked and still loads the
tools. Either way, the client's first start is then as fast as the later ones. With `--tools`
or `--mode`, it counts the tools a client would list.

### The name of the command

The line above names a package and no command, so `uvx` runs the command that has the
package's name, `datarobot-genai-mcp`. The package installs the same command as `datarobot-mcp`
too. To name the command yourself, put the package after `--from` and the command last:

```bash
uvx --from "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core" datarobot-mcp
```

Both lines start the same server, and flags go at the end of either. A uv older than 0.5.31
accepts only this longer form.

Three names are in play, and each is set in its own place:

| Name | What it is | Where it is set |
|---|---|---|
| `datarobot` in the examples on this page | The client's label for the server | The client's configuration |
| `datarobot-genai-mcp` or `datarobot-mcp` | The command `uvx` runs | The `uvx` line |
| `datarobot-mcp` unless you set another | The name the server gives the client when a session starts | `MCP_SERVER_NAME` |

### Pin a version

This command runs the template's latest release: each time it starts, `uvx` takes the newest
commit of the template's `main` branch, which holds one commit per release. An update therefore
arrives at the next start, without notice. To stay on one release, pin it.

Add the release tag after the repository name, in place of `<version>`:

```bash
uvx "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template@<version>#subdirectory=dr_mcp/mcp_core"
```

Use a release tag of the template, a plain number such as `11.15.0`, with no `v` in front. The
[tags page](https://github.com/datarobot-community/datarobot-mcp-template/tags) lists them.

In a client configuration, put the same address in the arguments. For example, in Claude Desktop:

```json
{
  "mcpServers": {
    "datarobot": {
      "command": "uvx",
      "args": ["datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template@<version>#subdirectory=dr_mcp/mcp_core"],
      "env": {
        "DATAROBOT_API_TOKEN": "<apiKey>",
        "DATAROBOT_ENDPOINT": "https://app.datarobot.com/api/v2"
      }
    }
  }
}
```

The other clients take the same address.

Two version numbers are in play. The template's release number is the tag you pin. The package
`datarobot-genai-mcp` that the address installs has a version of its own, in its `pyproject.toml`. It
changes when the server code changes, not with every template release, and you don't pin by it
with the git address.

Before it serves anything, the command checks the credential against DataRobot and stops with a
message that names the problem: no credential set, an unreachable endpoint, or a credential that
DataRobot refuses.

`python -m datarobot_genai_mcp.drmcp` runs the same command from an existing Python environment.

## Configure the credential

The packaged server reads its DataRobot credential from its environment, from the first of these
variables that is set:

| Variable | Contents | When the token is read |
|---|---|---|
| `DATAROBOT_TOKEN_COMMAND` | A command that prints a token and its expiry as JSON | At start, and again before the token expires |
| `DATAROBOT_API_TOKEN_FILE` | The path of a file that holds the token | At start, and again whenever the file changes |
| `DATAROBOT_API_TOKEN` | A DataRobot API key | At start |

The packaged server never reads a token from its command line, where other processes can see it.

Every credential goes to DataRobot as `Authorization: Bearer <token>`: DataRobot takes an API key
as Bearer too, and a JWT, such as a short-lived token from a sign-in flow, only as Bearer.

### Use a token command

A token command suits short-lived tokens, and an API key kept in a password manager or the
system's keychain. The packaged server runs it, reads one JSON object from its standard output,
and runs it again 60 seconds before `expires_at`:

```json
{"token": "<token>", "expires_at": "2027-01-15T10:00:00Z"}
```

The fields mean the following:

- `token` — the DataRobot credential.
- `expires_at` — an RFC 3339 time with a UTC offset, or seconds since the epoch. Without it,
  the packaged server keeps the token until it stops.

The command runs without a shell, so it can't contain pipes or redirection. To use them, wrap the
command in `sh -c`. When several tool calls need a fresh token at the same time, the command
runs once and every call uses its result.

```bash
export DATAROBOT_TOKEN_COMMAND="python /path/to/print_datarobot_token.py"
```

### Use a token file

A token file suits a process that already keeps a token fresh, such as a sidecar. The packaged
server reads the file again whenever its modification time changes, so a long session keeps
working as the token is replaced:

```bash
export DATAROBOT_API_TOKEN_FILE=/run/secrets/datarobot-token
```

A token file also keeps an API key out of an MCP client's configuration, where the key would be
stored as readable text. Save the key in a file with a text editor, for example
`~/.datarobot-mcp-key`, and let only your user read it:

```bash
chmod 600 ~/.datarobot-mcp-key
```

Then give the client the path in `DATAROBOT_API_TOKEN_FILE` instead of the key in
`DATAROBOT_API_TOKEN`. In a client's configuration file, write the path in full, for example
`/Users/<name>/.datarobot-mcp-key`: nothing replaces `~` or `$HOME` there.

## Configure the server

Flags take precedence over environment variables, which take precedence over a file passed with
`--env-file`. The following table lists the settings:

| Flag | Environment variable | Effect |
|---|---|---|
| `--tools TOKENS` | `DATAROBOT_MCP_TOOLS` | Serve only these tools: tool names, `dr_*` categories, and buckets, comma-separated. Default: every DataRobot tool but the Workload API ones. |
| `--mode {tools,search}` | `DATAROBOT_MCP_MODE` | `tools` lists every tool. `search` lists exactly two tools, `tool_search` and `call_tool`, so the client finds tools when it needs them. |
| `--dynamic-tools` | `MCP_SERVER_REGISTER_DYNAMIC_TOOLS_ON_STARTUP=true` | Also serve the DataRobot tool deployments the user can access. Default: off. |
| `--dynamic-prompts` | `MCP_SERVER_REGISTER_DYNAMIC_PROMPTS_ON_STARTUP=true` | Also serve the Prompt Management prompts the user can access. Default: off. |
| `--workload-tools` | `DATAROBOT_MCP_WORKLOAD_TOOLS=true` | Also serve the Workload API tools. They need a GenAI Builder or Agentic Builder seat license in DataRobot. Default: off. |
| `--env-file PATH` | | Read settings from a file of `NAME=value` lines. |
| `--check` | | Serve nothing: check the credential, load the tools, print both results, and exit. See [The first start](#the-first-start). |
| | `DATAROBOT_ENDPOINT` | The DataRobot API. Default: `https://app.datarobot.com/api/v2`. |
| | `MCP_SERVER_NAME` | The name the server gives the client when a session starts. Default: `datarobot-mcp`. |

The categories of DataRobot tools are `dr_predictive` (with `dr_catalog`, `dr_modeling`, and
`dr_predictions`), `dr_deployments`, `dr_development` (with `dr_file` and `dr_workload`), `dr_db`
(with `dr_vdb`), `dr_use_cases`, and `dr_documentation`. The `dr_dynamic_tools` bucket names the
tool deployments.

A tools list applies to everything the server lists, the tool deployments of `--dynamic-tools`
included. To keep them while narrowing the DataRobot tools, add `dr_dynamic_tools` to the list.

A tools list decides about the Workload API tools by itself. It serves them when it names them,
with `dr_workload`, `dr_development`, or a tool's name, and `--workload-tools` adds nothing to a
list.

### Examples: serve fewer tools

A tools list can only name what to keep. It has no way to name a tool to leave out, so to turn a
family off, list the families you keep. A single tool name also works in the list, for example
`--tools deployment_get_list,datarobot_usecases_list`.

The following table shows common ways to narrow what the server lists:

| What you want | Add at the end of the command | Tools listed |
|---|---|---|
| The default: every DataRobot tool but the Workload API ones | Nothing | 52 |
| Every DataRobot tool | `--workload-tools` | 73 |
| Only the Workload API tools | `--tools dr_workload` | 21 |
| Only predictions and deployments | `--tools dr_predictions,dr_deployments` | 14 |
| Only docs search and use cases | `--tools dr_documentation,dr_use_cases` | 4 |
| Search mode | `--mode search` | 2: `tool_search` and `call_tool` |

The following table shows the name to give `--tools` for each family:

| Family | Name for `--tools` | Tools |
|---|---|---|
| Predictive | `dr_predictive` (or its parts `dr_catalog`, `dr_modeling`, `dr_predictions`) plus `dr_deployments` | 34 |
| Workload (off by default) | `dr_workload` | 21 |
| Files | `dr_file` | 9 |
| Vector databases | `dr_db` | 5 |
| Use cases | `dr_use_cases` | 2 |
| Docs search | `dr_documentation` | 2 |

The counts are for this version of the template and change as tools are added.

Every tool carries MCP's two hints about what it does: `readOnlyHint` for a tool that only reads, and
`destructiveHint` for one that can change or remove something that exists. A client such as
Claude uses them to decide when to ask before it runs a tool.

In search mode, the client sees two tools. `tool_search` finds a tool by its description, and
`call_tool` runs it. Every tool stays reachable without filling the client's tool list.

In a client configuration, put the flags at the end of the `args` list, each word as its own
string, for example `"--tools", "dr_documentation,dr_use_cases"`.

`--tools` and `DATAROBOT_MCP_TOOLS` reject connector tools and categories, and `--mode` accepts
only `tools` and `search`.

## Connect an MCP client

Each MCP client starts the packaged server itself and stops it when the session ends. Two
clients, or two sessions of one client, each run a server process of their own, and the two
share nothing. The
following sections show the configuration for common clients. Replace `<apiKey>` with a
DataRobot API key, or use `DATAROBOT_TOKEN_COMMAND` instead of `DATAROBOT_API_TOKEN`.

### Claude Code

Add the server with the `claude mcp add` command:

```bash
claude mcp add datarobot \
  --env DATAROBOT_API_TOKEN=<apiKey> \
  --env DATAROBOT_ENDPOINT=https://app.datarobot.com/api/v2 \
  -- uvx "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core"
```

To serve fewer tools, append flags at the end of the line, for example `--tools dr_predictive`.

Claude Code saves the server for the folder you run the command in. To have it in every folder,
add `--scope user` after `datarobot`. In Claude Code, `/mcp` shows whether the server is
connected.

Claude Code saves the `--env` values, the API key included, as readable text in its settings.
To keep the key out of them, use a [token file](#use-a-token-file). The shell replaces `$HOME`
with your home folder before Claude Code saves the path:

```bash
claude mcp add datarobot \
  --env DATAROBOT_API_TOKEN_FILE=$HOME/.datarobot-mcp-key \
  --env DATAROBOT_ENDPOINT=https://app.datarobot.com/api/v2 \
  -- uvx "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core"
```

### Claude Desktop

Add the server to `claude_desktop_config.json`. To open the file, go to **Settings** >
**Developer** and click **Edit Config**. After you save it, quit Claude Desktop completely and
start it again:

```json
{
  "mcpServers": {
    "datarobot": {
      "command": "uvx",
      "args": ["datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core"],
      "env": {
        "DATAROBOT_API_TOKEN": "<apiKey>",
        "DATAROBOT_ENDPOINT": "https://app.datarobot.com/api/v2"
      }
    }
  }
}
```

### Cursor

Add the server to `.cursor/mcp.json` in a project, or to `~/.cursor/mcp.json` for every
project:

```json
{
  "mcpServers": {
    "datarobot": {
      "command": "uvx",
      "args": ["datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core", "--mode", "search"],
      "env": {
        "DATAROBOT_API_TOKEN": "<apiKey>",
        "DATAROBOT_ENDPOINT": "https://app.datarobot.com/api/v2"
      }
    }
  }
}
```

### VS Code

Add the server to `.vscode/mcp.json`. The `inputs` entry asks for the API key once, instead of
storing it in the file:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "datarobot-api-key",
      "description": "DataRobot API key",
      "password": true
    }
  ],
  "servers": {
    "datarobot": {
      "type": "stdio",
      "command": "uvx",
      "args": ["datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template#subdirectory=dr_mcp/mcp_core"],
      "env": {
        "DATAROBOT_API_TOKEN": "${input:datarobot-api-key}",
        "DATAROBOT_ENDPOINT": "https://app.datarobot.com/api/v2"
      }
    }
  }
}
```

## Serve the tools from a team MCP server

A team MCP server can serve the packaged tools next to its own. The server mounts them in-process,
and every call uses the calling user's credential, an API key or an external token such as an Okta
token over Cross-App Access, sent as `Bearer`.

To serve them, follow these steps:

1. Install the extra in the team server's environment:

   ```bash
   pip install "datarobot-genai-mcp[drmcp-builtin] @ git+https://github.com/datarobot-community/datarobot-mcp-template@<version>#subdirectory=dr_mcp/mcp_core"
   ```

2. Pass `packaged_tools` to `create_mcp_server()`:

   ```python
   from datarobot_genai_mcp.drmcp import DatarobotPackagedTools
   from datarobot_genai_mcp.drmcp import create_mcp_server

   server = create_mcp_server(
       packaged_tools=DatarobotPackagedTools(tools="dr_predictive,dr_use_cases"),
   )
   ```

   `DatarobotPackagedTools.from_env()` reads the tools from the `DATAROBOT_PACKAGED_TOOLS`
   environment variable or runtime parameter instead, and returns `None` when it is unset.

The following rules apply to mounted tools:

- **Names.** Each tool keeps its own name, the same name it has in `datarobot-mcp` and in Global
  MCP. If one of the team's tools has the same name, the server stops at startup and names both.
  To serve both, set a namespace: `DatarobotPackagedTools(namespace="dr")` names the mounted tools
  `dr_<tool>`. A namespace is at most 20 characters of lowercase letters, digits, and single
  underscores, and starts with a letter.
- **Filters.** The team server applies its filters, the `x-datarobot-mcp-*` request headers and
  the `DATAROBOT_MCP_*` defaults, once, to its whole tool list, team tools included.
- **Deployments and prompts.** Mounted, the packaged tools don't include tool deployments or
  prompts, which need a credential of the server's own at startup.
- **Workload API tools.** `DatarobotPackagedTools()` with no tools list mounts every DataRobot
  tool but the Workload API ones, and `DatarobotPackagedTools(workload_tools=True)` mounts those
  too. A tools list mounts them when it names them, for example `dr_workload`. Their callers
  need a GenAI Builder or Agentic Builder seat license.

> **Note:** Category filters such as `dr_predictive` match tools by their own names. With a
> namespace, filter mounted tools by their namespaced names instead.

## Troubleshoot

The packaged server prints its errors to standard error, which MCP clients show in their server
logs. A client may report only that the connection closed: to read the message, run the same
command in a terminal with `--check` at the end and the same variables set. The following table
lists the common ones:

| Message | Fix |
|---|---|
| `Not a valid package or extra name: "datarobot-genai-mcp[drmcp-builtin] @ git+..."` | The uv is older than 0.5.31. Update it, or name the command; see [The name of the command](#the-name-of-the-command). |
| The client reports that the `uvx` command wasn't found | Give the client the full path of `uvx` as the `command`; see [When a client can't find `uvx`](#when-a-client-cant-find-uvx). |
| The client reports a timeout the first time it starts the packaged server | Run the command once in a terminal with `--check`, then start the server again; see [The first start](#the-first-start). |
| `Can't read DATAROBOT_API_TOKEN_FILE '...'` | Check the path. In a client's configuration file, write it in full: nothing replaces `~` or `$HOME` there. |
| `No DataRobot credential found` | Set `DATAROBOT_TOKEN_COMMAND`, `DATAROBOT_API_TOKEN_FILE`, or `DATAROBOT_API_TOKEN`. |
| `Can't reach DataRobot at ...` | Check `DATAROBOT_ENDPOINT` and the network. |
| `DataRobot at ... refused the credential from ...` | Replace the credential; it is not valid or has expired. |
| `DataRobot at ... answered HTTP 404 to /version/` | Set `DATAROBOT_ENDPOINT` to the API address, which ends in `/api/v2`. |
| `DataRobot's packaged tools need datarobot-genai-mcp[drmcp-builtin]` | Install the `drmcp-builtin` extra: use the `uvx "datarobot-genai-mcp[drmcp-builtin] @ git+..."` form from [Run the packaged server](#run-the-packaged-server). |
| `... and these are connector tools: ...` | Remove the connector tools from `--tools`. The packaged server serves DataRobot tools only. |

## See also

- [Dynamic tools](dynamic-tools.md): how the packaged server turns tool deployments into tools.
