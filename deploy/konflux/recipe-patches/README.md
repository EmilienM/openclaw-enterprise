# Recipe patches

`deploy/konflux/assemble.py` applies these patches to the upstream recipes
(`Dockerfile` and `deploy/runtime/Dockerfile`), in sorted filename order, before
assembling the Konflux images. The patched recipe is never written to the tree;
only the generated `deploy/docker/Dockerfile.konflux.*` carries the result. A
patch that no longer applies fails `assemble.py --check` and names the patch.
That is the stale-patch gate. Each patch has an upstream change that would
remove it; until that change lands, refresh the patch against the current
recipe when `--check` reports it stale.

`runtime/openclaw-fork-patches.patch` applies only when
`deploy/konflux/openclaw-patches/` holds at least one `*.patch` (it does).
`controller/context-patches.patch` applies only when `deploy/konflux/patches/`
holds at least one `*.patch` (it holds none today, so the patch is dormant).

| Patch | What it does | The upstream change that removes it |
|---|---|---|
| `runtime/sticky-tmp.patch` | Restores `chmod 1777 /tmp` in the two bridge-test `RUN`s: OpenClaw refuses temp roots under a group/world-writable ancestor without the sticky bit, and CI build storage loses that bit | None expected; a CI-storage quirk, stays downstream |
| `runtime/test-runner-tuning.patch` | Raises the gateway test helper RPC timeout to 30 s and retries the flaky worker identity transport cases, for slow CI runners; applies on top of `sticky-tmp.patch` | None expected; a CI-runner quirk, stays downstream |
| `runtime/openclaw-fork-patches.patch` | Applies `deploy/konflux/openclaw-patches/*.patch` to the OpenClaw source in the `openclaw-source` stage, like the bridge patches above it | An optional extra-patches hook in the recipe |
| `runtime/bridge-tests-in-build.patch` | Bind-mounts the `openclaw-bridge-tests` stage into the `openclaw-runtime-assets` packaging `RUN`, which forces BuildKit to build the bridge tests as part of the default build. The mount is the point; nothing reads it. Downstream acceptance choice; likely stays | None expected; this one stays downstream |
| `runtime/yarn-ownership-guard.patch` | Runs the upstream Yarn-distribution chown only when the runtime base ships `/opt/yarn-v${YARN_VERSION}`: the Hummingbird HI base has no Yarn, and the unguarded `${YARN_VERSION:?}` fails the Konflux build | Upstream guarding the chown for bases without a Yarn distribution |
| `runtime/occ-build-revision.patch` | Drops the empty default on `ARG OCC_BUILD_REVISION` in the runtime stage, so the global `ARG OCC_BUILD_REVISION=${OCE_COMMIT}` from the base arguments reaches it | A global revision `ARG` in the recipe |
| `controller/bootstrap-offline.patch` | Builds a pnpm store from Hermeto archives and installs with the original lockfile and release-age policy, excluding optional dependencies | Upstream supporting an offline store and policy cache |
| `controller/console-theme.patch` | Installs the fork's default console theme in both final stages, so every controller target built from this checkout carries it (deploy/branding/README.md) | An optional theme hook in the recipe |
| `controller/context-patches.patch` | Applies [install manifest patches](../patches/README.md) before copying the frozen lock and workspace policy | An optional extra-patches hook in the recipe |
| `controller/occ-build-revision.patch` | Drops the empty default on `ARG OCC_BUILD_REVISION` in the `console-build` stage, like the runtime patch | A global revision `ARG` in the recipe |

`git apply` is used outside a git repository, from a temporary directory that
holds the recipe at its repository-relative path. The build bases carry
`git-core`, so the same mechanism runs inside the image build.

To regenerate a stale patch: edit the recipe to the desired state, capture the
change with `git diff -- <recipe> > deploy/konflux/recipe-patches/<image>/<patch>`,
then restore the recipe with `git restore <recipe>`. Verify with
`python3 deploy/konflux/assemble.py --check`.

Generate `runtime/openclaw-fork-patches.patch` with `git diff -U1`. The patch
inserts after the bridge-patch block, and the checksum lines above it change at
every OpenClaw bump. One line of context keeps those checksums out of the
patch, so the bumps do not stale it.

When the patch applies on top of earlier patches (the assembler applies them in
sorted filename order, as the table notes), generate the diff against that
baseline: copy the recipe to a scratch directory, `git apply` every earlier
patch in this directory in sorted order, edit, and diff against the scratch
base. The committed patch fails `git apply` against the raw recipe; that is
expected, and `--check` is the judge because it applies the series in order.
