# Deploy the first OpenShift Agent

Deploy one dedicated Codex Agent on the OpenShift cluster after OCC is installed
and private Agent routing is enabled. The Agent uses the OpenShell runtime
provider; ServicePrincipal credentials stay disabled because OpenShell cannot
project the Agent identity.

Run from the repository root with the private kubeconfig and the variables from
the installation.

This guide deploys a dedicated Codex Agent against the standard OpenAI
endpoint. For a dedicated native OpenClaw Agent against a custom
OpenAI-compatible model endpoint, start with
[Native Agent with a custom model endpoint](native-custom-endpoint.md).

## Select the tenant

For one person's Agents and model credentials, use a
[dedicated Namespace](create-agent-in-dedicated-namespace.md).

For a shared Agent, follow [Create Team Claw](create-team-claw.md).
For team access, use the [OCE user onboarding plan](user-onboarding.md).

The OCC Namespace ID and the Kubernetes tenant namespace are different values.

```bash
umask 077
export OCC_INPUT_DIRECTORY="$HOME/.local/state/openclaw-enterprise/rhoai"
export KUBECONFIG="$OCC_INPUT_DIRECTORY/kubeconfig"
export OCC_URL="https://$OCC_CONSOLE_HOST"
export OCC_SERVICE_KEY_FILE="$OCC_INPUT_DIRECTORY/initial-admin-service-key.json"

export OCC_NAMESPACE="$(deploy/rhoai/bin/occ namespace list -o json |
  jq -r '.[] | select(.name == "default") | .id')"
export TENANT_NAMESPACE="$(oc get namespaces \
  -l "openclaw.dev/namespace=$OCC_NAMESPACE" -o json |
  jq -er '.items | if length == 1 then .[0].metadata.name
    else error("expected one tenant namespace") end')"

deploy/rhoai/bin/occ namespace get "$OCC_NAMESPACE"
```

Expect the Namespace to be `ready`.

### Label the backing namespace for private routing

Attach the tenant to the private Gateway. The Envoy NetworkPolicy admits
supervisor Pods from attached namespaces so the workspace node can pair.

```bash
oc get namespace "$TENANT_NAMESPACE" -o json |
  jq -e --arg id "$OCC_NAMESPACE" '
    .metadata.labels["openclaw.dev/namespace"] == $id and
    .metadata.annotations["openclaw.dev/namespace-id"] == $id'

export ROUTING_LABEL="$(oc -n openclaw-system get gateway oce-agent-gateways -o json |
  jq -er '.spec.listeners[] | select(.name == "https") |
    .allowedRoutes.namespaces.selector.matchLabels["openclaw-enterprise.io/gateway"]')"
oc label namespace "$TENANT_NAMESPACE" \
  "openclaw-enterprise.io/gateway=$ROUTING_LABEL" --overwrite
```

## Register the model credential

Use an OpenAI API key authorized for the model in the Agent Configuration. The
selected TokenService keeps the credential and pushes a delivery copy to the
OpenShell gateway as a provider profile. This profile's gateway connection is
plaintext, so keep the cluster single-tenant. Keep the key out of shell history,
command arguments, and repository files. Source names are unique per Namespace
and share the Agent name's 200-character limit, so this guide derives them from
the Agent's display name; keep it short enough that `$AGENT_NAME-openai` fits.

```bash
# REQUIRED: display name for this Agent and its OpenClaw assistant.
export AGENT_NAME='<Agent display name>'
umask 077
read -r -s -p 'OpenAI API key: ' OPENAI_API_KEY
printf '\n'
printf '%s' "$OPENAI_API_KEY" |
  jq -Rs --arg name "$AGENT_NAME-openai" '{name: $name, type: "static",
    config: {provider_preset: "openai"}, secret: gsub("\n"; "")}' \
  > "$OCC_INPUT_DIRECTORY/credential-source.json"
unset OPENAI_API_KEY

export SOURCE_ID="$(deploy/rhoai/bin/occ credential-source create \
  --file "$OCC_INPUT_DIRECTORY/credential-source.json" -o json | jq -r .id)"
rm -f "$OCC_INPUT_DIRECTORY/credential-source.json"
test -n "$SOURCE_ID" && test "$SOURCE_ID" != null
deploy/rhoai/bin/occ credential-source get "$SOURCE_ID"
```

Expect `STATE` to be `ready`. To replace the stored key, send the new value as
`secret` to `occ credential-source update "$SOURCE_ID" --file ...`. An omitted
`config` keeps its saved value. `occ credential-source rotate` requests an OAuth
refresh from the Source's TokenService owner and does not replace a static key.

A custom OpenAI-compatible endpoint needs an approved static connection
template; the enrolled source then selects it. See
[Native Agent with a custom model endpoint](native-custom-endpoint.md) for the
complete procedure, including the native OpenClaw Harness.

## Create the Configuration and Agent

The dedicated Codex Configuration selects `codex/gpt-6-luna` with a fail-closed
provider URL. The authenticated Codex process reaches the model through
OpenShell. Do not put the API key in the Configuration.

```bash
export CONFIGURATION_FILE=deploy/rhoai/manifests/openshift/codex-luna-configuration.json

jq --arg name "$AGENT_NAME" \
  '.values.agents.entries.main.name = $name |
   .values.agents.entries.main.identity.name = $name' \
  "$CONFIGURATION_FILE" > "$OCC_INPUT_DIRECTORY/named-configuration.json"
export CONFIGURATION_ID="$(deploy/rhoai/bin/occ configuration create \
  --file "$OCC_INPUT_DIRECTORY/named-configuration.json" -o json | jq -r .id)"
```

To change a saved Configuration, send `occ configuration update ID --file`
with the values only: `update` refuses the `kind` field that `create`
requires.

```bash
jq -n --arg name "$AGENT_NAME" --arg configuration "$CONFIGURATION_ID" \
  --arg source "$SOURCE_ID" \
  '{name: $name, configurationId: $configuration,
    executionMode: "dedicated",
    harnessAuth: {method: "credential_source", sourceId: $source},
    credentialSources: [{sourceId: $source}]}' \
  > "$OCC_INPUT_DIRECTORY/agent.json"
deploy/rhoai/bin/occ agent create --file "$OCC_INPUT_DIRECTORY/agent.json" -o json \
  > "$OCC_INPUT_DIRECTORY/agent-response.json"

export AGENT_ID="$(jq -r .id "$OCC_INPUT_DIRECTORY/agent-response.json")"
export AGENT_SA="agent-$(printf '%s' "$AGENT_ID" | sha256sum |
  awk '{print substr($1, 1, 12)}')"
printf 'Agent ID: %s\nAgent ServiceAccount: %s\n' "$AGENT_ID" "$AGENT_SA"
```

Deployment grants the Agent service principal `operate` on the exact
credential source, and the Source's preset approves the model requests. No
network grant or Installation ceiling entry is needed.

## Deploy and verify

```bash
deploy/rhoai/bin/occ agent deploy "$AGENT_ID"
```

Record the returned revision ID. The first deployment creates the
OpenShell-managed workspace namespace; the gateway's workspace record alone does
not. The namespace is OpenShell-named and carries the managed-by, gateway-id,
and sandbox-workspace labels the pinned driver sets; the sandbox-workspace value
is the workspace name, which reuses this tenant's namespace name. Wait for it,
scoped to this tenant. The wait is bounded: on timeout it prints the deployment
status and exits.

```bash
export DEPLOYMENT_ID='<revision ID returned by deploy>'
workspace_namespace_ready=false
for _ in $(seq 1 100); do
  if oc get namespaces \
    -l "openshell.ai/managed-by=openshell,openshell.ai/gateway-id=openshell-gateway,openshell.ai/sandbox-workspace=$TENANT_NAMESPACE" \
    -o json | jq -e '.items | length == 1' >/dev/null; then
    workspace_namespace_ready=true
    break
  fi
  sleep 3
done
if [ "$workspace_namespace_ready" != true ]; then
  deploy/rhoai/bin/occ agent deployment-status "$AGENT_ID" "$DEPLOYMENT_ID"
  printf 'Timed out waiting for the managed workspace namespace.\n' >&2
  exit 1
fi
export WORKSPACE_NAMESPACE="$(oc get namespaces \
  -l "openshell.ai/managed-by=openshell,openshell.ai/gateway-id=openshell-gateway,openshell.ai/sandbox-workspace=$TENANT_NAMESPACE" \
  -o json | jq -er '.items | if length == 1 then .[0].metadata.name
    else error("select the managed workspace namespace explicitly") end')"
: "${WORKSPACE_NAMESPACE:?The first Agent deployment must create the managed workspace namespace}"
```

The `openshell-sandbox` ServiceAccount lives in this OpenShell-managed
workspace namespace, not the tenant namespace. The provider Harness keeps it
under `restricted-v2`; do not replace it with the Agent ServiceAccount. Verify
the managed identity keeps the default SCC:

```bash
oc auth can-i use scc/restricted-v2 -n "$WORKSPACE_NAMESPACE" \
  --as="system:serviceaccount:$WORKSPACE_NAMESPACE:openshell-sandbox"
```

Expect `yes`. Then check the deployment status and pairing evidence:

```bash
deploy/rhoai/bin/occ agent deployment-status "$AGENT_ID" "$DEPLOYMENT_ID"
oc -n "$TENANT_NAMESPACE" get secrets -o json |
  jq -e --arg prefix "workspace-node-${AGENT_SA#agent-}-" \
    '[.items[] | select(.metadata.name | startswith($prefix)) |
      select(.data.deviceId != null)] | length == 1'
```

Wait for `succeeded` and confirm the `jq` check prints `true`. Then
[enable OCC browser access](native-admin.md), grant the user access in
[OCE IAM](user-onboarding.md), and complete a model turn from the Agent's OCC page.

## Size native worker capacity for subagents

A dedicated native Agent runs its session turns as worker environments on the
Agent's Sandbox node, and every subagent the Agent spawns takes another one.
The node refuses additional sessions at capacity. The limit is
`drivers.compute.configuration.runtime.nativeOpenClawSessionCapacity` in the
Installation (default `8`, range `1`-`1024`); a Sandbox picks up a changed
value only after a redeploy.
Idle workers are not retired automatically, and an Agent orchestrating
parallel subagents also occupies a slot for its own turn, so size the limit
to the Agent's peak subagent concurrency plus one. Agents that only answer
chats never need more than the default.

## Add initial Agent files

Open the Agent's **Workspace files** tab in OCC. Bootstrap may already provide
`AGENTS.md`, `SOUL.md`, `IDENTITY.md`, and `USER.md`. Create only missing files
and edit existing instructions deliberately. Verify the Agent can read them from
`/sandbox/oce/workspace` during a model turn.

## Known Agent deploy defects

These are controller defects filed upstream, not operator errors, and no deploy
instruction prevents them. Each entry names the symptom in the logs or the
browser, the cause, and the recovery. Remove an entry when its fix ships.

The worker log keeps the real preparation error even when the deployment status
shows only `DEPENDENCY_UNAVAILABLE`. Read it with the message field, not the
generic summary:

```bash
oc -n openclaw-system logs deployment/openclaw-enterprise-worker |
  jq -r 'select(.event == "worker.compute-prepare-failed") | .message'
```

- **A stopped deploy never resumes and the worker polls `GetSandbox` without
  updating it.** The suspended Sandbox holds a spec the revision cannot replace
  ([openclaw-enterprise#8497](https://github.com/openclaw/openclaw-enterprise/issues/8497)).
  Delete the Sandbox custom resource while its pods are absent, stop the Agent,
  and deploy a fresh revision; the fresh create re-enrolls the workspace node.
