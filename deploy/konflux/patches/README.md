# Controller install patches

Use this directory only for temporary edits to the `package.json` files
copied into the controller dependencies stage. The root, `apps/controller`,
and the `audit`, `contracts`, `iam`, `occ` and `utils` packages are in scope.
The final stage copies the original manifests again, so carry runtime changes
such as `exports` or `main` in the source instead. The runtime image does
not apply these patches.

## Frozen inputs

Do not patch `pnpm-lock.yaml` or `pnpm-workspace.yaml`. Hermeto fetches the
workspace dependencies before the image build. A context patch cannot add
a missing tarball or change the policy used to validate publication times.
The dependencies stage copies both files after applying the patches.

For a dependency change, update the workspace manifests and root lockfile
together before prefetch. Run `python3 deploy/konflux/release-times.py --write`
from the repository root and include the generated frozen lock copy and
`release-times.json` in the same change. Keep the strict seven-day policy.
See the [offline build guide](../oce-controller/OFFLINE.md#refresh).

## Adding or refreshing a patch

No controller patches are currently carried. Document each new patch here
with its purpose and removal condition. Drop it when upstream ships the fix.

1. Start with a clean checkout and edit only the affected install manifests.
2. Save the diff, for example
   `git diff -- apps/controller/package.json > deploy/konflux/patches/01-install.patch`,
   then restore the manifest.
3. Run `python3 deploy/konflux/assemble.py oce-controller` and commit any
   regenerated Dockerfile changes. Adding the first patch or removing the last
   toggles the patch step.
4. Run `python3 deploy/konflux/assemble.py --check`. Locally and in CI, the
   assembler checks paths and applies the patches in filename order to a
   temporary copy. Verify the frozen offline install as well. A patch can
   apply cleanly and still require a different dependency graph.
