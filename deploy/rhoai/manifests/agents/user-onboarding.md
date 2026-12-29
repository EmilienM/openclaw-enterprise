# Onboard and manage OCE users on OpenShift

Use individual OpenClaw Enterprise (OCE) accounts for people who use or manage
Agents. OpenClaw Control Plane (OCC) authorizes each person on the requested
resource. For browser access, start from the OCC Console and use the native
Agent launcher. Pilot this path with the controller and runtime images you
intend to deploy.

## Choose the person's access

| Task                                                                                          | Access required                | Grants or scope                                                                                                                                                                                                                                  |
| --------------------------------------------------------------------------------------------- | ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Create or disable an OCC account, or link a Keycloak identity                                 | OCC Installation administrator | `installation:administer`. Linking and disabling also require authority over the target account's grants.                                                                                                                                        |
| Share an Agent or manage IAM in its Namespace                                                 | OCC Installation administrator | `installation:administer` and `namespace:read`. Creating a binding also requires `read` on its target.                                                                                                                                           |
| Enable **Policy editing** on an Agent                                                         | OCC Installation administrator | `installation:administer` and `agent:administer` on that Agent.                                                                                                                                                                                  |
| Manage Installation settings in OCC, including the network policy ceiling                     | OCC Installation administrator | `installation:administer` on the Installation.                                                                                                                                                                                                   |
| Install or upgrade OCE and OpenShell, or configure OCC SSO                                    | OpenShift cluster access       | Access to update the Helm release, its startup configuration and the affected cluster resources.                                                                                                                                                 |
| Prepare a backing Kubernetes namespace or admit an Agent Gateway                              | OpenShift cluster access       | Apply the tenant RoleBindings and required network policies.                                                                                                                                                                                     |
| Check a Kubernetes namespace stuck terminating                                                | OpenShift cluster access       | Read the backing namespace's status, finalizers, and remaining resources.                                                                                                                                                                        |
| Find and inspect an Agent                                                                     | Regular OCC user               | `namespace:read` and `agent:read`.                                                                                                                                                                                                               |
| Use **Open chat**, edit workspace files, or stop an Agent                                     | Regular OCC user               | `namespace:read` and `agent:read`. Chat needs `agent:interact`; the rest needs `agent:operate`.                                                                                                                                                  |
| Use **Open Agent UI** to administer one Agent's native Gateway                                | Regular OCC user               | `namespace:read`, `agent:read`, and `agent:administer`.                                                                                                                                                                                          |
| Create a Namespace and deploy your own Agent                                                  | Regular OCC user               | `namespace:create` and the configured [Owner Role](dedicated-namespaces.md#2-grant-namespace-creation-to-the-teammates). The Owner Role grants `agent:create` and access to Configurations, Presets, and model credentials in the new Namespace. |
| Read or edit an Agent's native Configuration in OCC                                           | Regular OCC user               | `configuration:read` on the Agent's Configuration. Add `configuration:update` to edit in **Draft → Configuration**. See [maintainer grants](#give-a-maintainer-control-of-one-agent) for credential dependencies.                                |
| Deploy saved settings and inspect versions                                                    | Regular OCC user               | `agent:deploy` and `agent_revision:read` on the Agent. Grant `agent:update` for changes to Agent settings.                                                                                                                                       |
| Read OpenShell policy and inspect observed denials                                            | Regular OCC user               | `agent:read` and `sandbox_policy:read`. Grant `agent:read_logs` to see denials. Use **Policy denials** on a deployed version.                                                                                                                    |
| Save or apply OpenShell network rules within the Installation ceiling                         | Regular OCC user               | `agent:manage_policy`, `sandbox_policy:read`, and `sandbox_policy:update`. An OCC Installation administrator enables **Policy editing** on the Agent first.                                                                                      |
| Delete an Agent or an empty OCC Namespace                                                     | Regular OCC user               | `agent:delete` or `namespace:delete` on the target. OCC handles teardown of resources it owns.                                                                                                                                                   |

Manage Keycloak users, group membership, and passwords with an administrator
account for the Keycloak realm.

For an existing Agent, bind `namespace:read` to its Namespace for discovery
and `agent:read` to the Agent. Use the
[IAM grant procedure](../../../../docs/guides/topics/iam.md#add-a-person) with
the person's Principal ID to add grants on their exact targets. Prefer a human
OCC session for attributable grants.
The `occ` CLI uses a service key, so its calls are attributed to the
ServicePrincipal. Use [configured Roles and Group bindings](../../../../docs/reference/authorization/default-users.md)
for broader access such as creation in one Namespace.

### Give a teammate a Control UI profile

Have the teammate sign in to OCC and select **Open chat** on a running Agent.
OCC grants `operator.sessions.write` to the person's native profile. The
profile supports personal display settings. Session visibility, sharing and
participation follow the Gateway's session rules. Have two teammates verify
that each can start a session and contribute to a session shared with them.
The Agent uses its configured model credential for ordinary shared use.
Keep individual model credentials and unrelated work in
[dedicated Namespaces](dedicated-namespaces.md) where isolation is required.

Grant Agent `interact` for this tier. Omit Agent `administer`, Configuration
`update`, Agent `manage_policy`, and SandboxPolicy `update`. Add `operate`
only for trusted teammates who also stop the Agent, edit workspace files, or
manage its automations. Native chat scope limits the Gateway connection.
People using a shared Agent can use its tools and workspace through the
Agent. See
[native scope and profiles](../../../../docs/reference/agent-native-admin.md#native-authority-and-drift)
and the [permission reference](../../../../docs/reference/cheatsheets/permissions.md#actions).

### Give teammates native administration of a shared Agent

For a team that shares responsibility for one Agent, grant each named member
`agent:administer` on that Agent. In OCC, an Installation administrator can
use [**Access → Share Agent**](../../../../docs/guides/console/agent-sharing.md)
with each member's Principal ID. This creates the exact Namespace discovery
and Agent read and admin bindings. Keep the member's existing `agent:operate`
binding for OCC operating actions. Use the IAM grant procedure above to add
it if needed.

The teammate signs in to OCC and selects **Open Agent UI**. OCC delegates
`operator.admin` for the shared Agent's Gateway. The grant includes its
conversations, native settings, tools, accessible credentials, and shared
automations. Keep [Gateway managed mode](../../../../docs/reference/agents/gateway-managed-mode.md)
enabled to restrict native configuration changes. OCC Configuration,
deployment, sandbox policy, and Installation administration each require
separate permissions.

### Give creators native administration of their Agents

On OpenShift, follow [Let existing users create and own Namespaces](dedicated-namespaces.md)
to grant a teammate access to create, deploy, and administer Agents under their
own account. Installation administration requires its own grant.

In `installation.yaml`,
set `iam.ownerRole` to the configured Owner Role. Include `agent:read`,
`agent:operate`, `agent:interact`, and `agent:administer` in that Role and
preserve the other permissions creators need on their resources. The
[IAM configuration example](../../../../docs/reference/authorization/default-users.md#installation-iam-configuration)
defines an `owner` Role with these permissions.

[Roll out the startup configuration](../../../../docs/guides/deploy/production-installation-changes.md)
to the API and worker. When a person creates an Agent, OCC binds the Owner
Role to that person on the exact Agent. After deployment, the creator can
select **Open Agent UI**. Give the creator `namespace:read` for discovery and
[enable browser access](native-admin.md) on the Agent.

Keep `agent:administer` out of Namespace-wide creator Group bindings for
per-Agent access. OCC applies the Owner Role across a Namespace when a person
creates that Namespace. If users create their own Namespaces and native admin
must stay scoped to individual Agents, use the
[per-Agent grants in the self-service workflow](dedicated-namespaces.md#give-the-person-native-administration-of-the-agent).
Before changing an existing Role, check its current bindings because OCC
updates the permissions for all of them. For an existing Agent whose owner
lacks the grant, [share that Agent](../../../../docs/guides/console/agent-sharing.md).
See [creator binding scopes](../../../../docs/reference/authorization/default-users.md#creators-own-what-they-create).

### Give a maintainer control of one Agent

Use a Configuration dedicated to the Agent. Changes to a shared Configuration
can affect each Agent that uses it on its next deployment.

| Target                               | Grants for a maintainer                                                                                                                     |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------- |
| The Agent's Namespace                | `namespace:read` for discovery.                                                                                                             |
| The exact Agent                      | `agent:read`, `agent:update`, and `agent:deploy` for settings and deployment. Add `agent_revision:read` for versions and deployment status. |
| The Agent's Configuration            | `configuration:read` and `configuration:update`. Edit it in **Draft → Configuration** and select **Deploy new version** to apply changes.   |
| The Agent's OpenShell network policy | `agent:manage_policy`, `sandbox_policy:read`, and `sandbox_policy:update`. Add `agent:read_logs` to review denials.                         |
| Credential Sources the Agent uses    | `credential_source:operate` on each Source required to save or deploy. Add `credential_source:read` to view or select a Source in OCC.      |
| Presets or ServiceAccounts in use    | Exact `preset:read` or `service_account:read` when needed.                                                                                  |
| The Agent's native Admin UI          | Add `agent:administer` when the maintainer needs **Open Agent UI**.                                                                         |

With native IAM, bind the Agent, Agent revision, and SandboxPolicy permissions
in one Role on the exact Agent. That binding covers its policy and future
versions. Bind the Configuration and its dependencies on their exact resources.
Use the IAM API or CLI to grant this access to selected maintainers of a shared
Agent. **Share Agent** adds Namespace discovery and native Admin UI access.
See [scopes and deployment checks](../../../../docs/reference/cheatsheets/permissions.md#resources-and-scopes).

For Agents a teammate creates, the documented [Owner Role](dedicated-namespaces.md#2-grant-namespace-creation-to-the-teammates)
includes the Configuration and policy permissions. For an Agent with an
existing owner, add any missing exact resource bindings.

An OCC Installation administrator enables **Policy editing** for each Agent
on its **Policy denials** tab. This step also applies to newly created Agents.
The switch requires `installation:administer` and `agent:administer` on that
Agent. Administrators can also set
[the same switch through the OCC API](../../../../docs/reference/api.md#patch-namespacesnamespaceidagentsagentidsandboxpolicyfacetediting).
The maintainer then uses **Manage rules** to save or apply additions. OCC
validates each rule against `sandboxNetworkPolicyCeiling` when it accepts the
change and again before live application. The ceiling starts empty. An OCC
Installation administrator changes it in **Settings → Network policy ceiling**
([Manage Installation network limits](../../../../docs/guides/topics/agent-sandbox-policy.md#manage-installation-network-limits)).
See [policy authority and admission](../../../../docs/reference/sandbox-policies.md#authority-and-admission).

If the console shows **Workspace files** alone, check Configuration and Agent
revision access. The `agent:operate` permission allows workspace access. With
[Gateway managed mode](../../../../docs/reference/agents/gateway-managed-mode.md)
enabled, edit native Configuration in the OCC draft.

## Provision and retire named accounts

1. Configure [Keycloak or another OIDC provider](../../../../docs/guides/deploy/oidc-sign-in.md)
   for OCC. Create each person's OCC account and attach the provider's immutable
   subject. For automated onboarding, use [OIDC enrollment](../../../../docs/reference/authentication/team-enrollment.md)
   with an explicit admission group and review the initial grants. Record the OCC
   user ID, Principal ID, selected access, target IDs and binding IDs in your
   access inventory.
2. Give each daily administrator a named sign-in. Follow
   [Appoint an administrator](../../../../docs/guides/topics/iam.md#appoint-an-administrator).
   A named administrator appointed through account creation receives the exact
   Installation grant. The bootstrap administrator's grant covers a wider set
   of resources. Give named administrators the Namespace and resource grants
   their duties require. Keep the designated local recovery account in a
   restricted credential vault for recovery and verify it before switching to
   `auth.passwordSignIn: recovery-only`.
3. Verify grants after each recipient signs in again. Check that a chat-only
   teammate sees **Open chat** and that shared Agent teammates and creators see
   **Open Agent UI** on the intended Agent. On a disposable shared Agent, have
   two teammates verify that both can manage the same automation. Check a
   second Agent outside their grants. Verify that a maintainer can save and
   deploy the dedicated Configuration, apply an approved network addition, and
   gets a refusal for a rule outside the approved scope. Check that the named
   administrator can perform the assigned operations and confirm the expected
   identity in the audit log.
4. For an Agent reassignment, remove the recorded bindings and check other
   direct and Group grants. For offboarding, [disable the OCC account](../../../../docs/guides/topics/iam.md#remove-a-person),
   remove its identity-provider access and revoke any separately issued service
   keys. Removing an identity-provider group membership alone does not remove
   existing OCC grants or end active sessions. Recheck browser access after
   revocation.

## Prepare the OpenShift access path

Viewers, teammates, maintainers and named Installation administrators can use
OCE with a local or OIDC identity. They need network access to the Console and
Agent HTTPS endpoints. The OpenShift administrator publishes those endpoints
and applies the [tenant RoleBindings](../../README.md#5-grant-tenant-access) for OCC's
API and worker ServiceAccounts. A person needs OpenShift access when their job
includes managing cluster resources.

For the pilot, follow [Enable OCC browser access](native-admin.md) to publish
Agent HTTPS endpoints through the OCC API and enable browser access on the
Agent. Verify delegated chat and administration from the Agent's OCC page.
Keep the OpenShell dashboard's login and role assignments separate from OCC
Agent grants.
