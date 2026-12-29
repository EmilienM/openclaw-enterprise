#!/usr/bin/env bash
# Prepare controller inputs in an empty directory or print a reusable cache path.
set -euo pipefail

root=$(git rev-parse --show-toplevel)
cd "$root"
run=.tekton/base-image-oce-controller-on-pull-request.yaml
engine=${CONTAINER_ENGINE:-podman}
scratch=$(mktemp -d "${TMPDIR:-/tmp}/oce-prefetch.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
# Never overlay uncommitted manifests onto a checkout labelled with HEAD.
if ! git diff --quiet HEAD -- "$run" package.json pnpm-lock.yaml pnpm-workspace.yaml \
    'apps/*/package.json' 'packages/*/package.json' 'prefetch-input/oce-controller/'; then
    echo "Commit the controller PipelineRun, manifests and prefetch inputs before prefetching." >&2
    exit 1
fi

python3 - "$scratch" "$run" <<'PY'
from pathlib import Path
import sys

import yaml

run = yaml.safe_load(Path(sys.argv[2]).read_text())["spec"]
inputs = next(p["value"] for p in run["params"] if p["name"] == "prefetch-input")
(Path(sys.argv[1]) / "input.json").write_text(inputs)
PY

if ! cmp -s pnpm-lock.yaml prefetch-input/oce-controller/pnpm-lock.yaml; then
    echo "Frozen controller lock differs from pnpm-lock.yaml. Review the konflux/oce-pins-refresh PR" >&2
    echo "or run python3 deploy/konflux/release-times.py --write and commit both generated inputs." >&2
    exit 1
fi
commit=$(git rev-parse HEAD)
if [[ ${1:-} == --cached ]]; then
    cache=${XDG_CACHE_HOME:-$HOME/.cache}/oce-controller
    mkdir -p "$cache"
    key=$(git hash-object "$0" "$scratch/input.json" | git hash-object --stdin)
    cached="$cache/$commit-$key"
    if [[ -d "$cached" ]]; then
        echo "$cached"
        exit 0
    fi
    output=$(mktemp -d "$cache/.pending.XXXXXXXX")
    trap 'rm -rf "$scratch" "$output"' EXIT
else
    output=$(cd "${1:?pass an empty output directory}" && pwd)
    [[ -z "$(ls -A "$output")" ]] || { echo "Prefetch output must be empty" >&2; exit 1; }
fi

# Hermeto needs a writable standalone checkout to derive VCS identity.
git init -q "$scratch/source"
git -C "$scratch/source" fetch -q --depth=1 "$root" "$commit"
git -C "$scratch/source" checkout -q --detach FETCH_HEAD
git -C "$scratch/source" remote add origin https://github.com/red-hat-data-services/openclaw-enterprise.git
# The standard 0.64.0 image is amd64 only. Its createrepo_c crashes
# under Rosetta, so use the multi-arch release on native ARM hosts.
hermeto=quay.io/konflux-ci/hermeto:0.64.0@sha256:3c7a8622981aec970c159e608500d75a01e6bb42564ec25a92369e178b6ace8f
case $(uname -m) in
    arm64|aarch64) hermeto=quay.io/konflux-ci/hermeto:0.65.1@sha256:ec67b5def27373dc30fe28a58cba42bf567f07c4fcdf534d217f26bd9463df79 ;;
esac
"$engine" run --rm --entrypoint konflux-build-cli \
    -v "$scratch/source:/src:Z" -v "$output:/output:Z" "$hermeto" \
    prefetch-dependencies --mode strict --source-dir /src --output-dir /output \
    --output-dir-mount-point /prefetch/output --env-files /tmp/prefetch.env --env-files /tmp/prefetch-env.json \
    --input "$(cat "$scratch/input.json")" >&2

if [[ ${1:-} == --cached ]]; then
    # Publish only complete results, even when two local builds race.
    python3 - "$output" "$cached" <<'PY'
from pathlib import Path
import sys
source, target = map(Path, sys.argv[1:])
try:
    source.rename(target)
except OSError:
    if not target.is_dir():
        raise
PY
    echo "$cached"
fi
