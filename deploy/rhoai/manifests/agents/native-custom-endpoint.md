# Native Agent with a custom model endpoint

Deploy a dedicated native OpenClaw Agent that reaches a custom OpenAI-compatible
HTTPS model endpoint whose base URL ends in `/v1`. The endpoint is approved
once as a connection template, the key is enrolled once as a static credential
source, and every Agent in the Namespace selects the same source. Complete
[Enable private Agent routing](../openshift/README.md#enable-private-agent-routing)
first, and create the Agent Namespace after that step, not before.

Set the shared identifiers once:

```bash
export MODEL_ENDPOINT_HOST='models.example.test'
export MODEL_ENDPOINT_BASE_URL="https://$MODEL_ENDPOINT_HOST/v1"
export AGENT_NAME='<Agent display name>'
```

## Select the tenant

Create the Namespace and wait for its tenant Kubernetes namespace:

```bash
export OCC_NAMESPACE="$(deploy/rhoai/bin/occ namespace create "$AGENT_NAME-tenant" \
  -o json | jq -r .id)"
until oc get namespaces -l "openclaw.dev/namespace=$OCC_NAMESPACE" \
  --no-headers 2>/dev/null | grep -q .; do sleep 10; done
export TENANT_NAMESPACE="$(oc get namespaces \
  -l "openclaw.dev/namespace=$OCC_NAMESPACE" -o json |
  jq -er '.items[0].metadata.name')"
```

Attach the tenant to the private Gateway and apply the tenant grants, exactly
as in [Select the tenant](README.md#select-the-tenant): the routing label is
required, or the Agent Gateway route stays refused and deployment retries
forever.

## Approve the endpoint and register the credential

Approve the endpoint once per Namespace with a static connection template. The
service key file authorizes the call; keep it out of shell history. The
destination path is the API the Configuration selects: `/v1/chat/completions`
for `openai-completions` providers, or `/v1/responses` for endpoints serving
the OpenAI Responses API.

```bash
jq -n --arg ns "$OCC_NAMESPACE" --arg host "$MODEL_ENDPOINT_HOST" \
  '{displayName: "Custom model endpoint", mode: "static", namespaceId: $ns,
    destinations: [{host: $host, method: "POST",
      path: "/v1/chat/completions", port: 443}]}' |
  curl -fsS -X POST "$OCC_URL/connection-templates" \
    -H "x-api-key: $(jq -r .data.key "$OCC_SERVICE_KEY_FILE")" \
    -H 'content-type: application/json' -d @- |
  jq -r .data.id > "$OCC_INPUT_DIRECTORY/model-template-id"
```

Enroll the API key as a static source bound to that template. The template, not
the source, carries the endpoint; do not set `config.provider_preset` beside a
`connectionTemplateId`, the API refuses both.

```bash
umask 077
jq -Rs --arg name "$AGENT_NAME-model" \
    --arg template "$(cat "$OCC_INPUT_DIRECTORY/model-template-id")" \
  '{name: $name, type: "static", connectionTemplateId: $template,
    secret: gsub("\n"; "")}' < /path/to/api-key \
  > "$OCC_INPUT_DIRECTORY/model-source.json"
deploy/rhoai/bin/occ credential-source create \
  --file "$OCC_INPUT_DIRECTORY/model-source.json" -o json |
  jq -r .id > "$OCC_INPUT_DIRECTORY/model-source-id"
rm -f "$OCC_INPUT_DIRECTORY/model-source.json"
```

Expect the source `STATE` to be `ready`.

The template approves the model request for every process in the Sandbox. No
Installation ceiling entry or per-Agent network grant is needed.

## Create the Configuration

The Configuration selects the provider, its model catalog, and the primary
model with fallbacks. Every catalog entry needs `contextWindow`, `maxTokens`,
and `cost` (`input`, `output`, `cacheRead`, `cacheWrite`). Set
`compat.supportsDeveloperRole: false` for endpoints that reject the developer
role. A model that serves tools only without an enabled reasoning effort maps
every level to `"none"` through `thinkingLevelMap` and lists
`compat.supportedReasoningEfforts: ["none"]`.

```bash
jq -n --arg url "$MODEL_ENDPOINT_BASE_URL" --arg agent "$AGENT_NAME" '{
  kind: "agent",
  values: {
    agents: {
      defaults: {
        model: {primary: "openai/primary-model",
          fallbacks: ["openai/fallback-model"]},
        modelPolicy: {allow: ["openai/primary-model", "openai/fallback-model"]},
        models: {
          "openai/primary-model": {agentRuntime: {id: "openclaw"}},
          "openai/fallback-model": {agentRuntime: {id: "openclaw"}}},
        thinkingDefault: "high"
      },
      entries: {main: {name: $agent, identity: {name: $agent}}}
    },
    gateway: {
      mode: "local", bind: "lan",
      controlUi: {enabled: true, allowedOrigins: [
        "http://127.0.0.1:18789", "http://localhost:18789"]},
      auth: {password: {source: "env", provider: "default",
        id: "OPENCLAW_GATEWAY_PASSWORD"}},
      http: {endpoints: {chatCompletions: {enabled: true}}}
    },
    models: {providers: {openai: {
      api: "openai-completions", baseUrl: $url,
      apiKey: {id: "OPENAI_API_KEY", provider: "model", source: "env"},
      models: [
        {id: "primary-model", name: "Primary", reasoning: true,
          input: ["text"], contextWindow: 1048576, maxTokens: 131072,
          cost: {input: 0, output: 0, cacheRead: 0, cacheWrite: 0},
          compat: {supportsDeveloperRole: false}},
        {id: "fallback-model", name: "Fallback", reasoning: true,
          input: ["text"], contextWindow: 1048576, maxTokens: 131072,
          cost: {input: 0, output: 0, cacheRead: 0, cacheWrite: 0},
          thinkingLevelMap: {off: "none", minimal: "none", low: "none",
            medium: "none", high: "none", xhigh: "none", max: "none"},
          compat: {supportsDeveloperRole: false,
            supportedReasoningEfforts: ["none"]}}]
    }}},
    secrets: {providers: {model: {
      allowlist: ["OPENAI_API_KEY"], source: "env"}}}
  }}' > "$OCC_INPUT_DIRECTORY/native-configuration.json"
deploy/rhoai/bin/occ configuration create \
  --file "$OCC_INPUT_DIRECTORY/native-configuration.json" -o json |
  jq -r .id > "$OCC_INPUT_DIRECTORY/native-configuration-id"
```

Keep the document free of the Codex plugin entry; native Agents use no plugin.

## Create the Agent and deploy

Create the Agent bound to the source, then deploy it. Deployment grants the
Agent service principal `operate` on the source.

```bash
jq -n --arg configuration "$(cat "$OCC_INPUT_DIRECTORY/native-configuration-id")" \
    --arg source "$(cat "$OCC_INPUT_DIRECTORY/model-source-id")" \
    --arg name "$AGENT_NAME" \
  '{name: $name, configurationId: $configuration,
    executionMode: "dedicated",
    harnessAuth: {method: "credential_source", sourceId: $source},
    credentialSources: [{sourceId: $source}]}' \
  > "$OCC_INPUT_DIRECTORY/native-agent.json"
deploy/rhoai/bin/occ agent create --file "$OCC_INPUT_DIRECTORY/native-agent.json" \
  -o json > "$OCC_INPUT_DIRECTORY/native-agent-response.json"
export AGENT_ID="$(jq -r .id "$OCC_INPUT_DIRECTORY/native-agent-response.json")"
export AGENT_SA="agent-$(printf '%s' "$AGENT_ID" | sha256sum |
  awk '{print substr($1, 1, 12)}')"
deploy/rhoai/bin/occ agent deploy "$AGENT_ID"
```

The deploy needs no Harness overrides: the revision takes the model provider
from the Agent Configuration.

## Verify

Require `succeeded` from `occ agent deployment-status "$AGENT_ID"`, then check
the model probe in the Sandbox logs. The first deployment creates the
OpenShell-managed workspace Namespace, named after the tenant:

```bash
export WORKSPACE_NAMESPACE="$(oc get namespaces \
  -l "openshell.ai/managed-by=openshell,openshell.ai/gateway-id=openshell-gateway,openshell.ai/sandbox-workspace=$TENANT_NAMESPACE" \
  -o json | jq -er '.items[0].metadata.name')"
oc logs -n "$WORKSPACE_NAMESPACE" "$(oc get pods -n "$WORKSPACE_NAMESPACE" \
  -l openshell.ai/managed-by=openshell -o name | head -1)" |
  grep 'model_probe'
```

[Enable OCC browser access](native-admin.md) and complete a model turn from the
Agent's OCC page. The Agent Gateway's catalog refresh reports a fetch failure
because the model key is delivered only inside the Sandbox.
