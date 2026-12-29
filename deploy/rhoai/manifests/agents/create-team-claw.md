# Create Team Claw in the OCC Console

Use a shared OpenClaw Control Plane (OCC) Namespace for a team Agent.
An Installation administrator prepares the Namespace, approves who can create
Agents there, and makes the Team Claw Preset available. A teammate creates the
Agent under their own account.

## Give teammates permission to create Agents

1. Create the shared Namespace in OCC and wait for **Ready**. If the cluster
   uses manual OpenShift preparation, follow
   [Prepare the backing namespace](dedicated-namespaces.md#prepare-the-backing-namespace).
2. Select a group for the people who will create Agents in this Namespace.
   On most clusters, give this access to the few teammates who maintain the
   team's Agents. On a shared development cluster, the administrator can give
   the same access to all current human teammates.
3. Merge this Role and binding into the
   [Installation IAM configuration](../../../../docs/reference/authorization/default-users.md#installation-iam-configuration).
   Replace `team-claw` with the exact OCC Namespace name. Use the group that
   [OIDC enrollment](../../../../docs/reference/authentication/team-enrollment.md#select-admission-and-initial-access)
   assigns to the intended accounts.

   ```yaml
   iam:
     roles:
       - id: team_claw_creator
         permissions:
           - namespace:read
           - agent:create
           - configuration:create
           - credential_source:create
           - preset:read
     roleBindings:
       - group: team-claw-creators
         role: team_claw_creator
         scope: { namespace: team-claw }
   ```

   Follow the [Installation rollout procedure](../../../../docs/guides/deploy/production-installation-changes.md).
   Have teammates sign in through Keycloak so OCC can apply their group membership.
   OCC's configured Owner Role controls access to each Agent the teammate creates.
   Keep grants to use an existing shared Agent separate.

4. [Create the **Team Claw** Preset](../../../../docs/guides/topics/agent-presets.md#create-a-preset)
   in the shared Namespace. Start with the installed **Standard Codex** template
   and copy `template.agent.initialWorkspaceFiles` from the
   [team workspace example](../presets/software-eng-team.json). Keep the
   model credential selection in the Console.

## Create the Agent

1. Sign in through **Continue with Keycloak**. Select the shared Namespace,
   then go to **Agents → Create Agent**.
2. In **Basics**, choose the **Team Claw** Preset. Fill in the requested
   variables and select **Use Preset** if the form shows that button.
3. Choose the provider and model. Under **Model credential**, select a
   Credential Source you can operate in this Namespace or choose
   **Add new credential…** and paste your provider key into the masked field.
4. Select **Create Agent**. If OCC saves a draft, follow
   [Create and deploy your Agent](create-agent-in-dedicated-namespace.md#create-and-deploy-your-agent)
   for the per-Agent Gateway setup and deployment.
5. After deployment succeeds, follow the
   [per-Agent browser access step](create-agent-in-dedicated-namespace.md#create-and-deploy-your-agent)
   before opening **Open Agent UI**.

## Connect Team Claw to Slack

Use a Dedicated Agent and [managed channel egress](../../README.md#other-profiles).
Follow the [OpenClaw Socket Mode setup](https://docs.openclaw.ai/channels/slack/setup#socket-mode-default)
for the Slack app's bot scopes and event subscriptions. Install the app in the
workspace that owns the target channel and add it to that channel. Use the
app-level token and the bot token for that same app.

1. In OCC **Credentials**, create or reuse two ready
   [TokenService-managed static Credential Sources](../../../../docs/reference/credential-sources/managed-static.md#console)
   in the Team Claw Namespace. Use the app-level token with
   [`connections:write`](https://docs.slack.dev/reference/scopes/connections.write/)
   for one Source and the workspace bot token for the other. Enter each value
   in its Source's write-only field.
2. Open the Team Claw draft and go to **Channels → Slack**. Select both Sources
   and enter the exact channel ID. Set who can use the Agent in that channel
   and whether a mention is required. Set direct-message access separately.
   See the [Slack editor](../../../../docs/guides/console/channels-and-credentials.md#slack-editor).
3. Save the Configuration and select **Deploy new version**. The maintainer
   needs `credential_source:operate` on both token Sources to save or deploy.
   Add exact `credential_source:read` for selection in OCC. See
   [Agent maintainer grants](user-onboarding.md#give-a-maintainer-control-of-one-agent).
   If OCC requests **Stop** first, wait for the current version to stop before
   deploying the draft.
4. Check for a Slack Socket Mode connection in the running version's Gateway
   logs. Ask a channel member to mention the Agent and verify a reply.

OCC maps both Sources to Gateway environment references. Its Slack Driver
configures the managed Envoy listener for `slack.com`, `slack-edge.com`, and
`slack-msgs.com`, including their subdomains, on TCP port 443. The channel ID
in the Agent Configuration controls which conversation the Agent accepts.

If OCC reports that an additive NetworkPolicy allows unrestricted direct
egress, inspect the policy UID in the Worker log. If it identifies
`openshell-sandbox-supervisors` in the Agent's backing Namespace, verify that
supervisor Pods lack the `openclaw.dev/workload-role: gateway` label. An
OpenShift cluster administrator can add this requirement to the policy's
`spec.podSelector.matchExpressions` and keep its supervisor match and rules:

```yaml
- key: openclaw.dev/workload-role
  operator: NotIn
  values: ["gateway"]
```

OCC can then verify that the supervisor policy excludes the Agent Gateway.
See the [managed channel egress enforcement rules](../../../../docs/reference/drivers/kubernetes-compute/channel-egress.md#enforcement).
