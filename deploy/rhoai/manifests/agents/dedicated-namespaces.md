<a id="give-a-user-a-dedicated-namespace"></a>
<a id="create-an-agent-in-a-dedicated-namespace"></a>

# Let existing users create and own Namespaces

Set up the creator group once in the OpenClaw Control Plane (OCC). After setup,
teammates sign in with Keycloak and receive the Owner Role in each Namespace they
create. The OpenShift administrator prepares the backing Kubernetes namespace
when OCC creates it.

<a id="let-existing-users-create-their-own-namespace"></a>

## Configure self-service Namespace creation

### 1. Sign in as the OCC administrator

Sign in to OCC with the Installation administrator account. Confirm each
teammate in the creator group has an OCC account. For any account that still
needs Keycloak sign-in, [attach its Keycloak identity](../../../../docs/guides/deploy/oidc-sign-in.md#attach-and-detach)
and have the teammate verify sign-in.

### 2. Grant Namespace creation to the teammates

The OpenShift administrator sets up creator access once for the intended group.

1. In the saved `installation.yaml`, merge the `namespace_creator` Role and
   Group binding below with the existing `iam` settings.

   ```yaml
   iam:
     roles:
       - id: namespace_creator
         permissions: [namespace:create]
     roleBindings:
       - group: namespace-creators
         role: namespace_creator
         scope: installation
   ```

   The Installation scope lets members request new Namespaces. The Role grants
   only `namespace:create`.

2. Set `iam.ownerRole` to the configured Owner Role. Use `owner` from the
   [IAM configuration example](../../../../docs/reference/authorization/default-users.md#installation-iam-configuration)
   when you need to define it. The Role grants access in the Namespace the
   teammate creates, including access to Presets and Credential Sources. Keep
   `configuration:read`, `configuration:update`, `agent:update`,
   `agent:deploy`, and `agent_revision:read` for configuration changes and
   deployment. Keep `agent:manage_policy`, `sandbox_policy:read`, and
   `sandbox_policy:update` for network rules, and `agent:administer` for
   **Open Agent UI**. Review existing Owner bindings before changing their Role.
3. In Keycloak, put the intended teammates in a group and
   [include its full path in the signed ID token](../../../../docs/guides/deploy/oidc-keycloak.md#create-the-oce-client).
   Configure [OIDC group enrollment](../../../../docs/reference/authentication/team-enrollment.md#select-admission-and-initial-access)
   in the OCC Helm values. This example uses the `/oce-namespace-creators`
   Keycloak group. Merge it into the provider's existing settings.

   ```yaml
   auth:
     oidc:
       scopes: openid
       enrollment:
         admission:
           groupsClaim: groups
           anyOf: [/oce-namespace-creators]
         createAccount:
           enabled: false
         groupIds: [group_config_namespace-creators]
   ```

   For this setup, the dedicated client supplies `groups` in the ID token and
   the OCC accounts are already linked. The explicit `openid` scope keeps the
   request within what the client accepts when enrollment is enabled.

   Every account admitted by this provider receives the creator Group at
   sign-in. To make Namespace creation available to all OCC teammates, add
   them to the Keycloak group. Check membership before enabling this policy
   because the group requirement also applies to existing users' sign-ins.
   Members can create more than one Namespace.

4. [Roll out the Installation configuration](../../../../docs/guides/deploy/production-installation-changes.md)
   and the [OIDC settings](../../../../docs/guides/deploy/oidc-sign-in.md#configure-the-chart).
   Ask a teammate to sign in again and verify that **Namespaces → Create
   Namespace** is available.

<a id="3-sign-in-as-yourself-and-create-the-namespace"></a>
<a id="4-create-and-deploy-your-agent"></a>
<a id="5-manage-your-agent"></a>

Share [Create an Agent in a dedicated Namespace](create-agent-in-dedicated-namespace.md)
with teammates after you verify creator access.

## Create a Namespace for a new OCC account

1. As an Installation administrator, follow [Create a Namespace in the console](../../../../docs/guides/console/create-namespace.md).
   [Prepare the backing namespace](#prepare-the-backing-namespace) as soon as it appears.
2. In `installation.yaml`, define `dedicated_namespace_owner` using the `owner`
   permissions from the
   [IAM configuration example](../../../../docs/reference/authorization/default-users.md#installation-iam-configuration).
   Omit `agent:administer` and `namespace:delete` from this Namespace-wide
   Role. Keep the permissions for editing Configurations, deploying Agents,
   managing policies, and using model credentials. Bind the Role to a Group in
   the intended Namespace. For `alex-agents`, add this entry under
   `iam.roleBindings` and preserve the other entries.

   ```yaml
   - group: alex-agents-owner
     role: dedicated_namespace_owner
     scope: { namespace: alex-agents }
   ```

3. Add `alex-agents-owner` to `iam.defaultUserGroups` for this account creation.
   [Roll out the updated startup configuration](../../../../docs/guides/deploy/production-installation-changes.md)
   to the API and worker. For an [immutable Installation Secret](../../UPGRADE.md#immutable-installation-secrets),
   stage a successor Secret, retain the `openclaw.dev/installation-id` annotation,
   and update `installation.secretName`. Create only the intended account while
   the dedicated Group is a default. Keep OIDC
   enrollment unset for explicit linking. If enrollment is already
   enabled, set its `groupIds` explicitly to its existing Groups before changing
   the defaults. This prevents other users joining the dedicated Group at sign-in.
4. [Create the account](../../../../docs/guides/topics/iam.md#add-a-person).
   Account creation adds it to the dedicated Group. Skip the exact-resource
   grant step. For Keycloak sign-in, [attach the user's OIDC identity](../../../../docs/guides/deploy/oidc-sign-in.md#attach-and-detach).
5. Remove `alex-agents-owner` from `iam.defaultUserGroups` and roll out the
   configuration again. Keep its Role and Namespace binding. The user keeps
   their membership and future accounts skip the dedicated Group.
6. Have the person sign in with their own account, select the ready Namespace,
   and follow [Create and deploy your Agent](create-agent-in-dedicated-namespace.md#create-and-deploy-your-agent).
   Grant native administration as described below before they check **Open
   Agent UI**. Have them follow [Manage your Agent](create-agent-in-dedicated-namespace.md#manage-your-agent).

For an existing OCC account in an administrator-created Namespace, use
[OIDC group enrollment](../../../../docs/reference/authentication/team-enrollment.md#select-admission-and-initial-access)
to add the intended member to its dedicated Group. Every identity admitted
by that policy receives the Group's grants. Use
[the self-service path](#let-existing-users-create-their-own-namespace) when
each admitted teammate needs a Namespace of their own.

### Give the person native administration of the Agent

Use [the Owner Role setup](user-onboarding.md#give-creators-native-administration-of-their-agents)
to grant `agent:administer` automatically on Agents the person creates in an
administrator-created Namespace. OCC delegates `operator.admin` when the person
selects **Open Agent UI**. To grant native access per Agent, use an Owner Role
without `agent:administer` and share each Agent separately.

Have the person create the Agent with their regular account so OCC assigns
the Owner binding to that Principal. Verify **Open Agent UI** on the intended
Agent. For an existing Agent whose owner lacks the grant, use
[**Access → Share Agent**](../../../../docs/guides/console/agent-sharing.md)
with their Principal ID.

## Prepare the backing namespace

If OCC created the backing namespace, the
[tenant RoleBindings CronJob](../openshift/README.md#enable-private-agent-routing)
prepares it: wait for **Ready** in OCC. Then go to
[Prepare the Agent Gateway](#prepare-the-agent-gateway).
For a Namespace on an existing OpenShift namespace, use the manual steps below.

Use the ID shown under the Namespace name in OCC. Run these commands from the
repository root with the target OpenShift cluster selected. Your OpenShift
account needs permission to apply the tenant RoleBindings and label the backing
namespace. Use your own OCC account to check readiness in the Console.

```bash
oc config current-context
export OCC_NAMESPACE='<OCC Namespace ID>'
deploy/rhoai/scripts/grant-tenant-access
```

The helper creates four RoleBindings in the backing namespace. Both OCC
ServiceAccounts are in `openclaw-system`.

| OCC ServiceAccount           | ClusterRole                         |
| ---------------------------- | ----------------------------------- |
| `openclaw-enterprise-worker` | `oce-openclaw-tenant-worker`        |
| `openclaw-enterprise-api`    | `oce-openclaw-gateway-observer`     |
| `openclaw-enterprise-api`    | `oce-openclaw-tenant-api`           |
| `openclaw-enterprise-api`    | `oce-openclaw-tenant-configuration` |

Set `TENANT_NAMESPACE` to the Kubernetes namespace name in parentheses in the
helper's `Tenant grants ready` output. Keep `OCC_NAMESPACE` set to the OCC ID.

```bash
export TENANT_NAMESPACE='<Kubernetes namespace printed by the helper>'
```

[Label the backing namespace for private routing](README.md#label-the-backing-namespace-for-private-routing).
Then refresh **Namespaces** in OCC and wait for **Ready** before deploying.

## Prepare the Agent Gateway

If the Installation uses per-Agent browser endpoints, follow
[Publish the Agent's browser endpoint](native-admin.md#publish-the-agents-admin-endpoint)
for the new Agent after OCC assigns its ID.
