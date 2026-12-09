# Run the compute suite natively

`kubernetes-compute-real.test.ts` runs in native mode when `OCC_TEST_KUBERNETES_RUNTIME_IMAGE`
selects a digest-pinned runtime image; the fixture image env stays as in
[the Kubernetes fixture](kubernetes.md#kubernetes-http-fixture). Native mode admits and
deploys Dedicated Agents through a real routed Gateway, so it also needs the
[private gateway routing prerequisites](kubernetes.md#run-private-gateway-routing)
(`OCC_TEST_ENVOY_GATEWAY_NAMESPACE`, `OCC_TEST_CERT_MANAGER_NAMESPACE`,
`OCC_TEST_GATEWAY_CA_CERT_PATH`, `OCC_TEST_GATEWAY_CA_KEY_PATH`, `NODE_EXTRA_CA_CERTS`) and a
private `OPENAI_API_KEY` (optionally `OCC_TEST_OPENAI_MODEL`): the real runtime authenticates
its model at Gateway startup, and the key registers as each Agent's Credential Source without
appearing in responses or logs. A missing prerequisite fails fast, with its name.

How the host-run API and worker reach the per-run Gateway depends on the host
operating system. On Linux, both reach it through an in-cluster relay: no hosts file and no
published port. On macOS, the relay publishes a loopback port through the container engine and
requires `OCC_DOCKER_RUNTIME_IMAGE`. Run
`node --test --test-concurrency=1 tests/integration/kubernetes-compute-real.test.ts`, and
remove the per-run `oce-gateways-*` namespace afterwards.
