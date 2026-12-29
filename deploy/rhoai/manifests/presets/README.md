# Team Agent presets

These installation defaults provide three dedicated Codex starting points:

| Preset              | Purpose                                              | Workspace sandbox |
| ------------------- | ---------------------------------------------------- | ----------------- |
| Chief of Staff      | Priorities, briefings, decisions, and follow-through | Read-only         |
| Software Eng Team   | Investigation, implementation, and code review       | Workspace write   |
| Question and Answer | Grounded answers with source references              | Read-only         |

All retain Standard Codex's on-request approvals and network configuration.
Users supply an Agent name, model, and model credential during creation. Role
instructions live in each template's initial `AGENTS.md`. These presets do not
provision integrations, credentials, additional team agents, or workloads.

These Presets select API-key authentication (`harnessAuth.method: api_key`)
and carry no credential. In the form, choose a ready model Credential Source
or select **Add new credential…**; see
[Create an Agent](../../../../docs/reference/console/create-and-deploy.md#create-an-agent).
If the Console saves the Agent as a draft, take the tenant setup from
[Select the tenant](../agents/README.md#select-the-tenant) (including the
routing-label attachment), but set `OCC_NAMESPACE` to the Namespace you
selected in the Console; that snippet's `default` selection is only an
example. Then derive the identifiers the remaining steps use:

```bash
export OCC_NAMESPACE='<Namespace ID selected in the Console>'
export TENANT_NAMESPACE="$(oc get namespaces \
  -l "openclaw.dev/namespace=$OCC_NAMESPACE" -o json |
  jq -er '.items | if length == 1 then .[0].metadata.name
    else error("expected one tenant namespace") end')"
export AGENT_NAME='<Agent display name used in the Console>'
export AGENT_ID="$(deploy/rhoai/bin/occ agent list -o json |
  jq -er --arg name "$AGENT_NAME" '[.[] | select(.name == $name)] |
    if length == 1 then .[0].id else error("expected one matching Agent") end')"
export AGENT_SA="agent-$(printf '%s' "$AGENT_ID" | sha256sum |
  awk '{print substr($1, 1, 12)}')"
```

Complete [Deploy and verify](../agents/README.md#deploy-and-verify) before use.

An invalid Preset file stops controller startup. Remove such a file, its
`presets.files` entry, and its projected key from the api, worker, and
initialization mount patches in the same update: a `presets.files` entry
without its file, or a projected key without its file, each stops startup.

## Install across Namespaces

Merge `installation-fragment.yaml` into the existing private Installation YAML,
appending the three `presets.files` entries to any existing files. Preserve the
current `includeDefaults` choice if bundled defaults are not wanted. Relative
paths resolve beside the mounted Installation YAML.

Create a new immutable startup Secret outside Git containing the updated
`installation.yaml`, the three JSON files, and any existing Secret data keys.
Preserve the previous Secret for rollback. Never save rendered Installation
inputs or Secret manifests in this repository.

The Helm chart projects only its selected Installation key. Its API and worker
Deployments, and the initialization Job that validates the Installation before
each install and upgrade, also need the three JSON keys projected into that
same volume. `api-mounts.yaml`, `worker-mounts.yaml`, and
`initialization-mounts.yaml` are strategic merge patches for that purpose. The
Job patch targets `oce-initialization`, the release name in this profile. They
assume the Installation key is `installation.yaml`; adjust it, and the Job name,
if using another. Apply the two Deployment patches through the release's
Kustomize/Helm post-render workflow, preserving all other projected items if
the installation has any.

The initialization Job is a Helm hook, and Helm 3 does not pass hooks to a
post-renderer, so that workflow does not patch the Job. Without the three keys,
its `installation-check` container refuses the Installation with
`PRESET_FILE_INVALID`. Until the Job gets the files another way, add these
Presets to one Namespace with
[Create a Preset](../../../../docs/guides/topics/agent-presets.md#create-a-preset):
each JSON file is the request body.

Keep the new Secret name in private Helm `installation.secretName` values and
refresh `controlPlane.installationChecksum`. Future Helm upgrades must retain
these projection patches and the three JSON files in any replacement Secret.

Validate with the selected OCE release's startup validator and render/admission
checks before changing the selected cluster. Updating controller startup restarts
API and worker and can briefly interrupt control-plane access. It does not require
runtime fleet redeployment. Verify the three names in each eligible Namespace
before removing rollback inputs.

In the console, select a Namespace and open **Agents → Create Agent → Preset
template**. Ordinary Preset read and Agent creation permissions still apply.
The defaults seed existing and new Namespaces as independent copies; changing a
Preset does not change existing Agents. Changing these JSON files does not
replace already saved custom same-name copies. Use the Preset API to update
those copies deliberately.
