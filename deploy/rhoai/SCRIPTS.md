# Deployment helpers

Each helper renders or validates private inputs; none applies serving resources
unless its table row says so. Run them from the repository root with the
variables named in the deployment guide. Keep outputs outside both checkouts.

| Script                       | Purpose                                                                                                   | Key inputs                                                                                                        |
| ---------------------------- | --------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `prepare-inputs`             | Write the private Helm values, Installation, and egress inputs for the IPv4 test profile.                 | `OCC_INPUT_DIRECTORY`, `OCC_CONSOLE_HOST`, `OCC_ADMIN_EMAIL`, `CONTROLLER_IMAGE`, `RUNTIME_IMAGE`, `OCE_CHECKOUT` |
| `prepare-kustomize`          | Render one private Kustomize overlay stage from checked-in base files plus private inputs.                | `OCC_INPUT_DIRECTORY`, a stage name                                                                               |
| `prepare-channel-egress`     | Verify the Envoy Gateway prerequisites and write the managed channel egress Helm and Installation inputs. | `OCC_INPUT_DIRECTORY`, `OCE_CHECKOUT`                                                                             |
| `build-occ`                  | Build the `occ` CLI into `deploy/rhoai/bin` from `OCE_CHECKOUT`.                                          | `OCE_CHECKOUT`                                                                                                    |
| `resolve-images`             | Pin the published OCE controller and runtime images by digest and write `images.env`.                     | `OCC_INPUT_DIRECTORY`, `OCE_CHECKOUT`                                                                             |
| `prepare-upgrade-profile`    | Render the owner-only `occ installation upgrade` profile from the saved deployment inputs.                | `OCC_INPUT_DIRECTORY`, `OCE_CHECKOUT`, `OCC_BIN`                                                                  |
| `resolve-runtime-source`     | Print the OpenClaw revision pinned by an OCE revision.                                                    | an OCE checkout and full OCE commit                                                                               |
| `validate-installation`      | Load an Installation file with the release's startup loader.                                              | `OCE_CHECKOUT`, an absolute Installation path                                                                     |
| `grant-tenant-access`        | Bind the OCE identities in the discovered tenant namespace **on the cluster**.                            | `OCC_NAMESPACE`                                                                                                   |
| `openshell-mtls-post-render` | Helm post-renderer that keeps the OpenShell gateway CA and its lifetime.                                  | none                                                                                                              |
| `dashboard-oidc-post-render` | Helm post-renderer that resolves the dashboard OIDC issuer to the router Service ClusterIP.               | `KEYCLOAK_HOST`, `ROUTER_IP`                                                                                      |
