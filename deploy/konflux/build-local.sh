#!/bin/bash
# Build an OCE Konflux image with podman the way the PipelineRuns do, then run
# its smoke test. Run from the repository root:
#
#     deploy/konflux/build-local.sh oce-controller
#     deploy/konflux/build-local.sh oce-runtime
set -euo pipefail

component="${1:?usage: deploy/konflux/build-local.sh oce-runtime|oce-controller}"
case "$component" in
    oce-runtime | oce-controller) ;;
    *)
        echo "unknown component: $component" >&2
        exit 1
        ;;
esac

commit=$(git rev-parse HEAD)
image="localhost/${component}:${commit:0:7}"
build_options=(
    --file "deploy/docker/Dockerfile.konflux.${component}"
    --build-arg-file "deploy/konflux/${component}/build-args.conf"
    --build-arg "OCE_COMMIT=${commit}"
    --tag "$image"
)
if [[ "$component" == oce-controller ]]; then
    if [[ -n "${CONTROLLER_PREFETCH_DIR:-}" ]]; then
        prefetch=$(cd "$CONTROLLER_PREFETCH_DIR" && pwd)
    else
        prefetch=$(deploy/konflux/prefetch-local.sh --cached)
    fi
    # Match the Konflux build task on the Podman host, which may be remote.
    host_arch=$(podman info --format '{{.Host.Arch}}')
    case "$host_arch" in
        amd64) arch=x86_64 ;;
        arm64) arch=aarch64 ;;
        *) echo "Unsupported controller architecture: $host_arch" >&2; exit 1 ;;
    esac
    build_options+=(--network=none
        --volume "$prefetch:/prefetch/output:ro,Z"
        --volume "$prefetch/deps/rpm/$arch/repos.d:/etc/yum.repos.d:ro,Z")
fi
podman build "${build_options[@]}" .
TEST_IMAGE="$image" OCE_COMMIT="$commit" bash "deploy/konflux/${component}/smoke-test.sh"
