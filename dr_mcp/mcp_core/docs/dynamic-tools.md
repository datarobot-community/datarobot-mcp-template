# Dynamic tools

A dynamic tool is a DataRobot deployment served as an MCP tool. The
[packaged server](packaged-server.md) (`datarobot-mcp`), started with `--dynamic-tools`, registers
the deployments tagged `tool` that the user can access when it starts. When a client calls the tool, the server sends the
request to the deployment and returns its response.

## Register a deployment as a tool

Most deployment types need no configuration beyond a tag. To register one, follow these steps:

1. Deploy the model or service to DataRobot.
2. Tag the deployment with `tool` as both the tag name and the tag value.
3. Start `datarobot-mcp` with `--dynamic-tools`, or restart it if it is running.

Without `--dynamic-tools`, `datarobot-mcp` serves no deployments.

A server built with `create_mcp_server()` registers deployments at startup when
`MCP_SERVER_REGISTER_DYNAMIC_TOOLS_ON_STARTUP=true`, using the server's own credential. Building
it with `enable_dynamic_tools=False` turns registration off whatever that variable says.

## Supported deployment types

The configuration a deployment needs depends on its type. The following table lists the types:

| Deployment type | Configuration needed |
|---|---|
| DataRobot native predictive models | None. Tag the deployment as `tool`. |
| DRUM structured predictions | None. Optionally define `inputSchema` in `model-metadata.yaml`. |
| DRUM agentic workflows | None. Optionally define `inputSchema` in `model-metadata.yaml`. |
| DRUM unstructured models | Define `inputSchema` in `model-metadata.yaml`. |
| Custom servers, such as FastAPI services | Expose an `/info/` endpoint with tool metadata. |

Dynamic tool registration doesn't register other MCP servers as tools.

## Registration requirements

Every deployment registered as a tool meets these requirements:

- It is active.
- It is tagged with `tool` as both the tag name and the tag value.

Some deployment types need more:

- DataRobot native models need nothing more.
- DRUM unstructured models define `inputSchema` in `model-metadata.yaml`.
- Custom servers expose `/info/` and return `endpoint`, `method`, and `input_schema`.

### Runtime API

An MCP server that runs over HTTP and keeps dynamic tools on also serves these endpoints, which
manage registrations while it runs:

- `GET /registeredDeployments/` lists the registered tools.
- `PUT /registeredDeployments/{deploymentId}` registers a tool.
- `DELETE /registeredDeployments/{deploymentId}` removes a tool.

The packaged server runs over stdio and registers deployments only when it starts.

## DRUM deployments

[DataRobot DRUM](https://pypi.org/project/datarobot-drum/) deployments usually work with little or
no additional configuration.

### Zero configuration

For these deployment types, tag the deployment as `tool` and the server registers it:

- Structured predictions, including binary, regression, and multiclass models
- Agentic workflows
- DataRobot native predictive models

### Unstructured models

For an `unstructured` target type, add `inputSchema` to `model-metadata.yaml`:

```yaml
name: "Fetch dataset"
description: "Fetches a dataset from DataRobot Data Registry"
type: inference
targetType: unstructured
inputSchema:
  type: object
  properties:
    json:
      type: object
      properties:
        dataset_id:
          type: string
          description: Dataset ID from Data Registry
        limit:
          type: integer
          default: 100
      required:
        - dataset_id
```

The following rules apply:

- Define request parameters for unstructured models under the `json` property.
- Exposing input schemas from `model-metadata.yaml` requires `datarobot-drum` 1.17.2 or later.

### Optional custom schema

A custom schema overrides the fallback schema, which gives the LLM better guidance or tighter
control over the request shape:

```yaml
inputSchema:
  type: object
  properties:
    data:
      type: string
      description: "CSV with columns: transaction_amount, user_age, merchant_category"
  required:
    - data
```

## Custom server deployments

For FastAPI, Flask, and similar services, expose an `/info/` endpoint that returns tool metadata.

### Required `/info/` response

The `/info/` endpoint returns the tool's endpoint, HTTP method, and input schema:

```json
{
  "endpoint": "/weather/{city}",
  "method": "GET",
  "input_schema": {
    "type": "object",
    "properties": {}
  }
}
```

### FastAPI example

The following service describes a weather endpoint as a tool:

```python
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI()


class WeatherRequest(BaseModel):
    class PathParams(BaseModel):
        city: str = Field(description="City name")

    class QueryParams(BaseModel):
        units: str = Field(default="metric", description="metric or imperial")

    path_params: PathParams
    query_params: QueryParams | None = None


@app.get("/info/")
async def metadata():
    return {
        # Custom model deployments expose custom server routes behind directAccess/.
        "endpoint": "directAccess/weather/{city}",
        "method": "GET",
        "input_schema": WeatherRequest.model_json_schema(),
    }


@app.get("/weather/{city}")
async def get_weather(city: str, units: str = "metric"):
    return {"city": city, "temp": 22, "units": units}
```

### Request mapping

The server turns a tool call into a request to the deployment. Given this tool call:

```json
{
  "path_params": {"city": "paris"},
  "query_params": {"units": "imperial"}
}
```

the MCP server sends a request like this one:

```text
GET <baseUrl>/directAccess/weather/paris?units=imperial
```

In it, `<baseUrl>` is the deployment's prediction URL, and `directAccess/` is the prefix of
custom server endpoints in custom model deployments.

## Input schema reference

The input schema groups a tool's parameters by where they go in the HTTP request.

### Parameter groups

The following table maps each group to the part of the request it fills:

| Group | Purpose | Example |
|---|---|---|
| `path_params` | Substitutes values into the URL path | `{city}` becomes `paris` |
| `query_params` | Adds query-string parameters | `?units=imperial` |
| `data` | Sends a raw request body, such as CSV | Not used in the weather example |
| `json` | Sends a JSON request body | Not used in the weather example |

### Rules

An input schema follows these rules:

- `path_params` and `query_params` are flat objects.
- `data` and `json` can contain nested structures.
- Every `{param}` in the endpoint is present in `path_params`.
- An empty schema registers only when `MCP_SERVER_TOOL_REGISTRATION_ALLOW_EMPTY_SCHEMA=true`.

## Troubleshoot

The following sections help when a deployment doesn't appear as a tool.

### Check the deployment

These commands inspect the deployment and, for DRUM and custom servers, its `/info/` endpoint.
Replace `<deploymentId>` with the deployment ID:

```bash
export DEPLOYMENT_ID=<deploymentId>

# Check that the deployment is active and tagged correctly.
curl -H "Authorization: Bearer $DATAROBOT_API_TOKEN" \
  "$DATAROBOT_ENDPOINT/deployments/$DEPLOYMENT_ID/" | jq .

# Check the /info/ endpoint of a DRUM or custom server deployment.
curl -H "Authorization: Bearer $DATAROBOT_API_TOKEN" \
  "$DATAROBOT_ENDPOINT/deployments/$DEPLOYMENT_ID/directAccess/info/" | jq .
```

`DATAROBOT_ENDPOINT` ends in `/api/v2`, for example `https://app.datarobot.com/api/v2`.

### Common errors

The following table lists registration errors and their fixes:

| Error | Fix |
|---|---|
| Missing `input_schema` | Add `input_schema` to the `/info/` response for custom servers, or add `inputSchema` to `model-metadata.yaml` for DRUM unstructured models. |
| Unsupported top-level property | Use only `path_params`, `query_params`, `data`, and `json`. |
| Nested structure in `path_params` | Flatten the structure or move it to `json`. |
| Missing path parameter | Define every path variable from the endpoint in `path_params`. |
