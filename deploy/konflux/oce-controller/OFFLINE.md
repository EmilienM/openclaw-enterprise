# Controller offline dependencies

The controller PipelineRuns request RPM, npm and pnpm inputs from Hermeto.
Konflux and the local build mount the output at `/prefetch/output` and the
target architecture's `deps/rpm/<arch>/repos.d` at `/etc/yum.repos.d`.
DNF installs `git-core`, `tar` and `gzip` by name from Hermeto's local
repository with RPM signature checks enabled. Regenerate any manually
cached output created with the old mount path.

The separate
[npm bootstrap](../../../prefetch-input/oce-controller/npm/package.json)
pins corepack and pnpm so the SBOM identifies both as npm packages.
The build primes an empty npm cache with the two local archives and runs
`npm ci --offline --ignore-scripts`. Both tools provide a pnpm command. The
build selects pnpm's own CLI explicitly to prevent a corepack download.

Standard Hermeto rewrites the root lockfile for local tarball resolution.
The controller keeps an exact copy in `prefetch-input/oce-controller/` for
the final install. CI compares the two before injection. The builder imports
the rewritten lockfile from Hermeto's build config into an isolated store.
Only this local import trusts the rewritten URLs. The production install uses
the unchanged copy with `--offline --frozen-lockfile --prod --no-optional
--ignore-scripts` and explicitly disables lockfile trust.

Hermeto does not include npm publication dates. The builder seeds only
pnpm 11's full metadata time fields from `release-times.json`, bound to
the SHA-256 digests of the frozen lock and downstream approvals. The
snapshot also records the minimum age, strict and missing-time settings
and sorted upstream exclusions. Regenerate it when these settings change.
Comments, formatting and unrelated workspace changes do not invalidate it.
pnpm probes abbreviated metadata even in offline mode,
so the script directs those probes to a closed loopback port. pnpm checks
the workspace's strict seven-day policy itself. Missing dates and
unapproved young releases block the build. No verification receipt is supplied. CI independently regenerates
the snapshot from npm and checks every locked integrity. Require this check
before merging and review the cache format on pnpm upgrades.

## Reproduce

Run `deploy/konflux/build-local.sh oce-controller` from the repository root
with Podman, Python 3 with PyYAML, and Git. Commit PipelineRun, manifest and
prefetch input changes first. Prefetch uses a clean checkout of HEAD.
The helper selects Hermeto 0.64.0 on amd64 and the multi-architecture
0.65.1 on ARM to avoid running the RPM metadata generator under emulation.

The local build caches complete outputs under
`${XDG_CACHE_HOME:-$HOME/.cache}/oce-controller`, keyed by commit, helper,
and prefetch inputs. Delete old entries to
reclaim space or force a refresh. Allow space for the scratch checkout and
the full tarball set on a cache miss (about 580 MiB of prefetch inputs before
store creation, plus temporary files). Set `TMPDIR` to a disk-backed directory
for scratch work and `XDG_CACHE_HOME` for the cache.

To prefetch once and reuse the inputs on both build architectures, run
`deploy/konflux/prefetch-local.sh "$output"` with an empty
directory, then set `CONTROLLER_PREFETCH_DIR="$output"` when building. Select
a native Podman host for each architecture. The helper also accepts
`CONTAINER_ENGINE=docker` for the prefetch containers.

## RPM sources

The controller's RPM and npm locks live in
[`prefetch-input/oce-controller/`](../../../prefetch-input/oce-controller/).
The workspace `pnpm-lock.yaml` stays at the repository root.
[`rpms.in.yaml`](../../../prefetch-input/oce-controller/rpms.in.yaml) references
[`hummingbird.repo`](../../../prefetch-input/oce-controller/hummingbird.repo), which follows the
pinned builder's `/etc/yum.repos.d/hummingbird.repo` with the source repository
enabled for the solver. The builder uses Hummingbird OS packages and signing
keys. If the builder changes distribution, select the matching approved RHEL
and RHOAI repositories and regenerate both architectures before building.

## Refresh

After every controller `HI_BUILDER` change, regenerate and review the lock
for both architectures. The solver reads the stage's base image and extracts
its RPM database without executing any Dockerfile instructions. No existing
lock, prefetch directory or pnpm build arguments are needed.

Regenerate the RPM lock from the repository root with

```sh
(cd prefetch-input/oce-controller && rpm-lockfile-prototype --outfile rpms.lock.yaml rpms.in.yaml)
```

The requested packages are git-core, gzip and tar. The solver accounts for the packages
already installed in each architecture's builder. The runtime stage installs
no additional RPMs.

When the root packageManager pin changes, update the npm bootstrap dependency
and the component build args together.
For corepack, update the bootstrap dependency and `COREPACK_VERSION` in
`deploy/konflux/bases/oce-controller.stages`, then regenerate the Dockerfile.
Refresh the npm lock with `npm install --package-lock-only --ignore-scripts`
from `prefetch-input/oce-controller/npm`. Run the Konflux pins tests to check
the versions and the workspace pnpm digest.

The Konflux pins-refresh workflow regenerates both controller inputs after
syncs and retries daily. It reads the merged root lock without resolving new
versions. Each registry integrity must match, each timestamp must be present
and the strict workspace minimum must be at least seven days. Failures leave
both inputs unchanged. Main pushes covered by the workflow, manual runs,
the refresh PR and PRs changing `prefetch-input/oce-controller/` verify both
files against the registry. Other PRs validate policy and approval structure
offline. Only the full check verifies publication times and eligibility.
A root lock change can leave the controller build blocked until the
[refresh PR](https://github.com/red-hat-data-services/openclaw-enterprise/pulls?q=is%3Apr+is%3Aopen+head%3Akonflux%2Foce-pins-refresh)
merges. Review and merge that PR promptly for daily delivery.

For a young dependency, check the reported package and earliest eligible UTC
time. See the downstream review process below for urgent fixes.
After the blocker clears, wait for
the daily retry or start a refresh manually.

```sh
gh workflow run konflux-oce-pins-refresh.yml -R red-hat-data-services/openclaw-enterprise --ref main
```

For manual recovery use your own branch off current main. The bot overwrites
its refresh branch. Run from the root with registry access and Python 3.11+
with PyYAML, review the staged diff and submit both inputs in one PR.

```sh
python3 deploy/konflux/release-times.py --write
python3 deploy/konflux/release-times.py --check
git add prefetch-input/oce-controller/{pnpm-lock.yaml,release-times.json}
```

Both generated PipelineRuns use the standard `pipelines/full-container.yaml`
on `main`. The PMT source is `agentic-base-images/main/config.yaml` in
`red-hat-data-services/aipcc-product-management-configs`.

Keep `hermetic: "false"` in PMT and both runs during preparation. Verify the
controller builds before enabling network isolation in a separate PMT change.
Regenerate the runs and validate both architectures with `hermetic: "true"`.

## Downstream approval for urgent dependency fixes

The controller defaults to seven days with strict enforcement and requires
a publication date for every locked version. An upstream exception alone
cannot waive the waiting period. The refresh job never writes
[`release-age-approvals.json`](../../../prefetch-input/oce-controller/release-age-approvals.json).
Keep this downstream file empty (`{}`) unless a specific fix needs review.

1. Verify the upstream change and advisory. The workspace must already list
   the exact stable `name@major.minor.patch` (scoped names are supported)
   under `minimumReleaseAgeExclude`. Ranges, wildcards and tags fail.
2. In a downstream PR, add that exact key to the approvals file with an
   object containing `integrity` (the full locked SHA-512 SRI string) and
   `reason` (the advisory or issue and why the fix cannot wait). Verify the
   tarball integrity against npm independently. Do not add an exception to
   the workspace to make a failing refresh pass.
3. Run `python3 deploy/konflux/release-times.py --write` and then
   `python3 deploy/konflux/release-times.py --check`. Include the generated
   snapshot and frozen lock if changed. Have a downstream maintainer review
   the exact version, integrity and justification before merging. The
   generator validates file contents and does not authenticate GitHub
   reviewers.
4. The waiver affects only the age check before publication plus seven days.
   Registry integrity, actual publication dates, all other dependencies and
   the frozen offline install remain mandatory. A stricter workspace minimum
   cannot be waived. Remove the record when upstream drops the exclusion
   and regenerate the snapshot. A leftover approval alone has no effect.

To revoke early, remove the approval and regenerate the snapshot. An
unapproved exact upstream exclusion follows the normal waiting period.
The daily retry succeeds once the package reaches the configured minimum
age, even if upstream still lists the exclusion. A stricter minimum applies
to every package, including approved versions.

Before the frozen install, the builder checks pnpm’s effective policy against
the snapshot. It removes unapproved exclusions from the temporary workspace,
verifies the resulting settings and restores the original file on exit.
A downstream record alone never adds an exclusion.
