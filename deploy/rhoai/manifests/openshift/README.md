# OpenShift Kustomize stages

Supporting Kubernetes resources for the OpenShift deployment, grouped by
deployment stage. Follow the [deployment guide](../../README.md) for the ordered
procedure, private inputs, and Helm releases; this page owns the Kustomize
inventory and the stage reference.

```text
deploy/rhoai/manifests/openshift/
├── base/                          Resource manifests grouped by deployment stage
│   ├── kustomization.yaml         All base resources for inspection
│   └── operators/, database/, admission/, openshell/, control-plane/, routing/
├── overlays/test/                 Test profile, with a Kustomization for each stage
├── openshell-mtls/                mTLS gateway profile and dashboard values
└── ../../scripts/                 prepare-kustomize, resolve-images, grant-tenant-access
```

Render one stage directly:

```bash
oc kustomize deploy/rhoai/manifests/openshift/overlays/test/operators
```

## Stage reference

| Stage           | Resources                                                                             | Prerequisite                                                                     |
| --------------- | ------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `operators`     | PostgreSQL and cert-manager Namespaces, OperatorGroups, Subscriptions                 | Verify the pinned catalog entries.                                               |
| `database`      | PostgreSQL cluster                                                                    | Wait for the PostgreSQL Operator and CRD.                                        |
| `admission`     | Control-plane Namespace                                                               | None. OCE Pods use the stock `restricted-v2` SCC.                                |
| `openshell`     | OpenShell Namespace, RuntimeClass, gateway ingress policy                             | Apply admission first; verify node labels and OpenShell pins.                    |
| `control-plane` | PostgreSQL egress, Console Route                                                      | Run `prepare-inputs`; prepare `console-route.yaml` with this cluster's hostname. |
| `routing`       | Envoy Namespace, exact controller SCC grants, GatewayClass, supervisor ingress policy | Verify Gateway API compatibility and select the Helm chart version.              |

Apply dependent stages in this order, with readiness checks between them. Apply
the OpenShell ingress policy before its Helm release. The routing stage supplies
the controller SCC grants before Envoy starts; its GatewayClass becomes accepted
after Envoy is running. Helm releases, SQL initialization, and endpoint
discovery stay in the deployment guide and the OCE installation documentation.

## Prepare and apply a stage

`prepare-kustomize` copies the selected checked-in base and overlay into the
private input directory and adds the deployment overrides. It needs `oc`, `yq`,
and `python3`. For `control-plane`, it turns the prepared Console Route into
an explicit JSON patch.

```bash
: "${OCC_INPUT_DIRECTORY:?Set the existing private input directory}"
deploy/rhoai/scripts/prepare-kustomize operators
oc kustomize "$OCC_INPUT_DIRECTORY/kustomize/overlays/test/operators"
oc apply --dry-run=server -k "$OCC_INPUT_DIRECTORY/kustomize/overlays/test/operators"
oc apply -k "$OCC_INPUT_DIRECTORY/kustomize/overlays/test/operators"
```

Inspect the patches and `rendered.yaml` before the server dry run. The helper
does not query or change the cluster, read Secrets, or change the active
context. Regenerate a private overlay after changing its source or inputs.

Example hostnames, network addresses, and `${VARIABLE}` values need private
deployment overrides. Review the storage class and operator pins against the
target cluster. Private stage directories use mode `0700` and their files mode
`0600`; do not commit private patches or rendered credentials.

## Enable private Agent routing

Dedicated Codex storage needs private Envoy routing; OCC rejects a revision while
routing is disabled. Run this after the OCC installation and before creating an
Agent. Check the OpenShift-managed Gateway API bundle first, keep its CRDs under
OpenShift management, and install only Envoy's CRDs with the exact controller
SCC grants.

```bash
export ENVOY_CHARTS="$OCC_INPUT_DIRECTORY/envoy-charts"
install -d -m 700 "$ENVOY_CHARTS"
helm pull oci://docker.io/envoyproxy/gateway-crds-helm --version v1.7.5 \
  --destination "$ENVOY_CHARTS" >"$ENVOY_CHARTS/gateway-crds.pull" 2>&1
test "$(sed -n 's/^Digest: //p' "$ENVOY_CHARTS/gateway-crds.pull")" = \
  sha256:f952368c9543948a9637178ddf37d0f90fda2560e4e0f54b3489b700a7b817fd
helm pull oci://docker.io/envoyproxy/gateway-helm --version v1.7.5 \
  --destination "$ENVOY_CHARTS" >"$ENVOY_CHARTS/gateway.pull" 2>&1
test "$(sed -n 's/^Digest: //p' "$ENVOY_CHARTS/gateway.pull")" = \
  sha256:94a3efa254e19731a0e8093f563221c98f34d102b8fcfaf5cc37dd2f3e52739d
oc get crd gateways.gateway.networking.k8s.io \
  -o go-template='{{ index .metadata.annotations "gateway.networking.k8s.io/bundle-version" }}{{ "\n" }}'
oc create namespace envoy-gateway-system --dry-run=client -o yaml | oc apply -f -
oc apply -f deploy/rhoai/manifests/openshift/base/routing/envoy-controller-scc-rbac.yaml
helm template eg-crds "$ENVOY_CHARTS/gateway-crds-helm-v1.7.5.tgz" \
  --set crds.gatewayAPI.enabled=false \
  --set crds.envoyGateway.enabled=true \
  > "$OCC_INPUT_DIRECTORY/envoy-gateway-crds.yaml"
oc apply --server-side -f "$OCC_INPUT_DIRECTORY/envoy-gateway-crds.yaml"
helm upgrade --install eg "$ENVOY_CHARTS/gateway-helm-v1.7.5.tgz" \
  -n envoy-gateway-system --skip-crds --wait --timeout 7m
oc apply -f deploy/rhoai/manifests/openshift/base/routing/envoy-gateway-class.yaml
oc get gatewayclass eg
```

The digests pin the v1.7.5 chart artifacts. Change a digest only together with
its version, and refresh both from a trusted registry pull.

Expect the GatewayClass `Accepted` condition to be `True`. Then create a private
routing key and enable routing. `prepare-inputs` writes the private Gateway
hostname with the full cluster DNS name; keep it, because the chart derives the
short `.svc` form from an empty value and the sandbox resolver cannot resolve
that form. The same upgrade enables the automatic tenant RoleBindings of the
chart: a CronJob then prepares each backing namespace that OCC creates.

```bash
test -e "$OCC_INPUT_DIRECTORY/gateway-api-key" || \
  (umask 077; python3 -c 'import secrets; print(secrets.token_hex(32), end="")' \
    > "$OCC_INPUT_DIRECTORY/gateway-api-key")
oc -n openclaw-system create secret generic occ-private-gateway-key \
  --from-file=occ="$OCC_INPUT_DIRECTORY/gateway-api-key"
export ENVOY_SERVICE="occ-gateway-$(printf '%s' 'openclaw-system/oce-agent-gateways' | \
  sha256sum | cut -c1-12)"
# An empty hostname leaves Agent deploys in WORKSPACE_NODE_PENDING: the chart
# derives the short ".svc" form, which the sandbox resolver cannot resolve.
yq -e '(.gatewayRouting.private.hostname // "") != ""' \
  "$OCC_INPUT_DIRECTORY/values.yaml" >/dev/null ||
  { echo 'gatewayRouting.private.hostname is empty; run prepare-inputs bootstrap.' >&2; exit 1; }
yq -i '.gatewayRouting.enabled = true |
  .gatewayRouting.gatewayClassName = "eg" |
  .gatewayRouting.private.apiKeySecretName = "occ-private-gateway-key" |
  .tenantRoleBindings.enabled = true' \
  "$OCC_INPUT_DIRECTORY/values.yaml"
helm upgrade --install oce "$OCE_CHECKOUT/deploy/helm/openclaw-enterprise" \
  --namespace openclaw-system -f "$OCC_INPUT_DIRECTORY/values.yaml" \
  --wait --timeout 7m
```

Grant `nonroot-v2` only to the generated Envoy data-plane ServiceAccount, then
verify the data plane and Gateway:

```bash
export ENVOY_DEPLOY="$(oc -n envoy-gateway-system get deployments \
  -l gateway.envoyproxy.io/owning-gateway-namespace=openclaw-system,gateway.envoyproxy.io/owning-gateway-name=oce-agent-gateways \
  -o jsonpath='{.items[0].metadata.name}')"
export ENVOY_SA="$(oc -n envoy-gateway-system get deployment "$ENVOY_DEPLOY" \
  -o jsonpath='{.spec.template.spec.serviceAccountName}')"
oc -n envoy-gateway-system create rolebinding eg-private-dataplane-nonroot \
  --role=eg-nonroot-v2 --serviceaccount="envoy-gateway-system:$ENVOY_SA"
oc -n envoy-gateway-system rollout status deployment/"$ENVOY_DEPLOY" --timeout=3m
oc apply -f deploy/rhoai/manifests/openshift/base/routing/openshell-managed-supervisor-ingress.yaml
oc -n envoy-gateway-system get service "$ENVOY_SERVICE"
oc -n openclaw-system get gateway oce-agent-gateways
```

Routing is chart-managed: it lives in the Helm values only. Never add a Compute
`gatewayRouting` block to the Installation; the chart rejects it. Remove the
direct `gatewayClients` entry, set the pod network CIDR as the Agent Gateways'
trusted proxy range, replace the startup Secret, and restart OCC. The chart's
initialization job validates this routed Installation shape; the offline
`validate-installation` script cannot, because it does not see the chart's
routing settings and requires a `gatewayClients` entry the chart replaces.

```bash
export POD_NETWORK_CIDR="$(oc get network.config.openshift.io cluster \
  -o jsonpath='{.spec.clusterNetwork[0].cidr}')"
yq -i 'del(.drivers.compute.configuration.network.gatewayClients) |
  .drivers.compute.configuration.network.gatewayTrustedProxyCidrs = [strenv(POD_NETWORK_CIDR)]' \
  "$OCC_INPUT_DIRECTORY/installation.yaml"
oc -n openclaw-system create secret generic occ-installation-startup \
  --from-file=installation.yaml="$OCC_INPUT_DIRECTORY/installation.yaml" \
  --dry-run=client -o json | jq '{data:.data}' | \
  oc -n openclaw-system patch secret occ-installation-startup \
    --type=merge --patch-file=/dev/stdin
oc -n openclaw-system rollout restart \
  deployment/openclaw-enterprise-api deployment/openclaw-enterprise-worker
oc -n openclaw-system rollout status deployment/openclaw-enterprise-api --timeout=4m
oc -n openclaw-system rollout status deployment/openclaw-enterprise-worker --timeout=4m
```

Then complete
[Enable routing for existing Namespaces and Agents](../../../../docs/guides/deploy/workspace-routing.md#enable-routing-for-existing-namespaces-and-agents),
skipping the existing-Agent redeployment steps when there is no Agent yet. Finish
with ready API and worker Deployments and `Programmed=True` on the Gateway.

Last, give the tenant RoleBindings CronJob its access. It has none until you
create its ClusterRoleBinding. As the
[upstream procedure](../../../../docs/guides/deploy/production-agents.md#enable-automatic-tenant-rolebindings)
requires, first check that the admission policies of the chart refuse these
two server dry runs:

```bash
export TENANT_NAMESPACE="$(oc get namespaces \
  -l "openclaw.dev/namespace=$OCC_NAMESPACE" -o jsonpath='{.items[0].metadata.name}')"
oc -n openclaw-system create rolebinding oce-openclaw-tenant-bindings-admission-probe \
  --clusterrole=oce-openclaw-tenant-api \
  --serviceaccount=openclaw-system:openclaw-enterprise-api --dry-run=server
oc label namespace "$TENANT_NAMESPACE" \
  app.kubernetes.io/managed-by=admission-check --overwrite --dry-run=server
```

The first must report `Tenant bindings require an active managed Namespace`,
and the second
`Only the OCC Worker can change managed Namespace identity markers`. Then:

```bash
oc create clusterrolebinding oce-openclaw-tenant-bindings \
  --clusterrole=oce-openclaw-tenant-bindings \
  --serviceaccount=openclaw-system:openclaw-enterprise-tenant-bindings
```

From now on, a Namespace that OCC creates becomes **Ready** within about a
minute, with no grant command. A Namespace on an existing OpenShift namespace
still needs
[manual preparation](../agents/dedicated-namespaces.md#prepare-the-backing-namespace).

## Enable Agent browser access through OCC

After private routing is ready, follow [Enable OCC browser access](../agents/native-admin.md)
to publish the Agent HTTPS endpoint through the OCC API and enable browser
access on the Agent. [Grant access in OCE IAM](../agents/user-onboarding.md).
