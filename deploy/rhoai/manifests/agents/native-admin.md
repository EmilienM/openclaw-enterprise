# Enable OCC browser access

Publish an HTTPS endpoint that lets people open an Agent's native UI from OCC.
OCC checks the user's session and exact Agent grant before relaying traffic to
the private Agent Gateway. Agent `interact` enables **Open chat** on a compatible
runtime. Agent `administer` enables **Open Agent UI**.

Complete [Deploy and verify](README.md#deploy-and-verify) first. The launcher
needs private Gateway routing and a serving Agent revision. The chart keeps
`agentNativeAdmin.enabled` false during bootstrap. Keep the
[`occ-workspace-files` machine policy](../../../../docs/reference/agent-native-admin.md#requirements)
in the Agent Configuration. Assign human access in OCC IAM.

## Enable the launcher

`prepare-inputs` fills `agentNativeAdmin.domain` with `agents.` plus the Console
host's parent domain. Check that Agent hosts under that suffix resolve to
the serving OpenShift router. With shared browser sessions, reserve the
Console and Agent hosts' parent domain for trusted OCE ingress. See
[production requirements](../../../../docs/guides/deploy/native-admin.md#production-requirements).

Enable the launcher and roll the control plane:

```bash
yq -i '.agentNativeAdmin.enabled = true' "$OCC_INPUT_DIRECTORY/values.yaml"
helm upgrade --install oce "$OCE_CHECKOUT/deploy/helm/openclaw-enterprise" \
  --namespace openclaw-system -f "$OCC_INPUT_DIRECTORY/values.yaml" \
  --wait --timeout 7m
```

The example uses an HTTP-01 certificate for each Agent hostname. Apply the
public issuer and its solver network policy once per cluster:

```bash
TLS_NAMESPACE=openclaw-system envsubst < deploy/rhoai/manifests/native-admin/issuer.yaml |
  oc apply -f -
TLS_NAMESPACE=openclaw-system envsubst < deploy/rhoai/manifests/native-admin/solver-network-policy.yaml |
  oc apply -f -
```

Set `TLS_NAMESPACE` in the command line, not as a separate export: a missing
value silently applies the objects in the current context's project, not in
`openclaw-system`, and a namespace-scoped teardown will not remove them.

<a id="publish-the-agents-admin-endpoint"></a>

## Publish the Agent's browser endpoint

If the Installation uses per-Agent ingress, an OpenShift cluster administrator
publishes each Agent's hostname once. Do this before users select **Open Agent UI**
or **Open chat**. The Ingress sends browser traffic to the OCC API, which checks
the user's Agent permissions.

Sign in to OCC as an Installation administrator. Follow
[Configure each Agent](../../../../docs/guides/deploy/native-admin.md#configure-each-agent)
to read the Agent's native access status. Use its exact `data.host` for the
OpenShift Ingress and certificate.

```bash
export ENDPOINT_HOST='<hostname from the Agent native access status>'
export ENDPOINT_NAME="occ-admin-${AGENT_SA#agent-}"
export ENDPOINT_SERVICE=openclaw-enterprise-api
export ENDPOINT_PORT=8080
for f in ingress certificate; do
  TLS_NAMESPACE=openclaw-system envsubst < "deploy/rhoai/manifests/native-admin/$f.yaml" |
    oc apply -f -
done
oc -n openclaw-system wait --for=condition=Ready \
  certificate/"$ENDPOINT_NAME" --timeout=5m
```

Check that OpenShift admits the Route for `ENDPOINT_HOST` and the certificate is
**Ready**. The Console can show the launcher as soon as the Agent is serving.
If the browser shows OpenShift's default certificate or **Application is not
available**, check the Route and certificate for this hostname.

<a id="declare-the-browser-access-the-console-checks"></a>

## Enable browser access on the Agent

Follow [Configure each Agent](../../../../docs/guides/deploy/native-admin.md#configure-each-agent)
to merge and save the trusted-proxy settings for `occ-workspace-files` and
the exact `data.origin` from the status response. Keep the Agent's existing
model Source, Harness, and Secret references.

Deploy the updated Configuration and confirm the new deployment is `succeeded`
and native access is `available`. If OCC refuses replacement of an active
revision, [stop the Agent](../../../../docs/guides/console/agent-details.md#stop-and-resume),
wait for `stopped` with no active revision, and deploy again.

[Grant access in OCE IAM](user-onboarding.md). A chat-only teammate selects
**Open chat**. Shared Agent teammates and creators with native administration
select **Open Agent UI**. Verify one model turn for each access tier you grant.
