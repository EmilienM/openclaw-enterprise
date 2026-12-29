# Create an Agent in a dedicated Namespace

Use your own OpenClaw Control Plane (OCC) account. If you already have a ready
Namespace, [create and deploy your Agent](#create-and-deploy-your-agent).
If you need your own Namespace and **Create Namespace** is missing from the
**Namespaces** page, ask your administrator to
[set up creator access](dedicated-namespaces.md#configure-self-service-namespace-creation).

## Create your Namespace

1. Sign in through **Continue with Keycloak** to pick up the creator grant.
2. Open **Namespaces → Create Namespace** and enter a unique name, for
   example `alex-claw`. Create it under your own account to get the configured
   Owner Role in that Namespace. OCC creates the backing OpenShift namespace.
3. The cluster prepares the backing namespace within about a minute. Refresh
   **Namespaces** in OCC and wait for **Ready** before deploying.

## Create and deploy your Agent

1. In your Namespace, open **Agents → Create Agent**. Choose the Harness,
   model, and a model Credential Source from this Namespace. Use
   **Add new credential…** to register your model key when needed.
   Select **Enable browser chat** if the Installation has
   [OCC browser access](native-admin.md) enabled.
2. Select **Create Agent**. If the form offers **Save Agent draft**, save
   the draft. Send the Agent ID to the OpenShift administrator so they can
   [prepare its Gateway](dedicated-namespaces.md#prepare-the-agent-gateway).
3. If first-time provisioning starts, watch the **Deployment** tab. For a
   saved draft, choose **Open draft → Deploy new version**.
   For a failed first deployment, follow
   [the recovery guidance for the existing Agent](../../../../docs/reference/console/create-and-deploy.md#create-an-agent).
4. After deployment succeeds, check browser access. If the cluster uses
   per-Agent ingress, ask the OpenShift administrator to
   [publish the Agent's browser endpoint](native-admin.md#publish-the-agents-admin-endpoint)
   and wait for its certificate. Then select **Open Agent UI** and send a test
   message. OCC checks your Owner Role's `agent:administer` permission.

For a custom model endpoint, use the settings in
[Native Agent with a custom model endpoint](native-custom-endpoint.md).

If your Installation grants native access per Agent, ask your OCC
Installation administrator to [share the Agent with you](../../../../docs/guides/console/agent-sharing.md).

## Manage your Agent

- To change OpenClaw settings, open the Agent's draft **Configuration**, save
  your changes, and select **Deploy new version**. Use a Configuration
  dedicated to your Agent so the change affects only your Agent.
- To review and allow OpenShell network requests, ask an OCC Installation
  administrator with `agent:administer` on your Agent to turn on **Policy
  editing** in **Policy denials**. Then use **Manage rules** to review,
  validate, and save rules under your own account. Apply them to the running
  version when OCC offers that action, or deploy a new version to apply saved
  rules. The Owner Role includes the policy grants. The administrator enables
  editing once for each Agent. Each rule must fit the Installation's
  `sandboxNetworkPolicyCeiling`.
  See [Agent maintainer grants](user-onboarding.md#give-a-maintainer-control-of-one-agent)
  for the Administrator and Owner Role permissions.
