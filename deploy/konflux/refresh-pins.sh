#!/usr/bin/env bash
# Refresh the OCE Konflux pins after an upstream sync and propose them in one
# pull request. .github/workflows/konflux-oce-pins-refresh.yml runs this from
# the repository root, on main with full history, with a GH_TOKEN that can push
# branches, open pull requests and dispatch workflows.
#
# Every sync moves OCE_UPSTREAM_COMMIT, so the pull request changes both
# build-args files and its merge starts both Konflux on-push builds. The
# Dockerfiles regenerate from the recipes with deploy/konflux/assemble.py; when
# that fails (an upstream recipe change near a patch context), the pull request
# stays a draft with the output.
set -euo pipefail

branch=konflux/oce-pins-refresh
confs=(deploy/konflux/oce-runtime/build-args.conf deploy/konflux/oce-controller/build-args.conf)
dockerfiles=(deploy/docker/Dockerfile.konflux.oce-runtime deploy/docker/Dockerfile.konflux.oce-controller)
controller_inputs=(prefetch-input/oce-controller/pnpm-lock.yaml prefetch-input/oce-controller/release-times.json)
workflow=.github/workflows/konflux-oce-pins-refresh.yml

# The workflow starts from a clean main checkout. Never replace local edits.
git diff --exit-code HEAD -- "${controller_inputs[@]}" >/dev/null || {
    echo "ERROR: uncommitted controller inputs" >&2
    exit 1
}
main=$(git rev-parse HEAD)
# The newest "Merge remote-tracking branch 'upstream/main'" reachable from HEAD,
# not only on the first-parent line: a sync can also land through a
# sync/upstream-* pull request, whose merge carries the upstream merge inside
# its branch. Its second parent is the synced upstream commit in both cases.
upstream=$(git log --merges -1 --format=%P \
    --grep="^Merge remote-tracking branch 'upstream/main'" HEAD | cut -d' ' -f2)
if ! [[ $upstream =~ ^[0-9a-f]{40}$ ]]; then
    echo "ERROR: no upstream sync merge reachable from ${main}" >&2
    exit 1
fi
# A feature branch can merge a stale upstream copy later than a newer direct
# sync landed on main, so the newest reachable merge does not always carry the
# newest upstream commit. Never move the record backward: keep the recorded
# commit unless the newly found one already contains it.
recorded=$(sed -n 's/^OCE_UPSTREAM_COMMIT=//p' "${confs[0]}")
if [[ -n $recorded ]] && git merge-base --is-ancestor "$upstream" "$recorded" && [[ $upstream != "$recorded" ]]; then
    echo "WARNING: the newest sync merge carries upstream ${upstream:0:9}, which is older than the recorded ${recorded:0:9}; keeping the record" >&2
    upstream=$recorded
fi

# A manifest the pins writer can no longer read fails the refresh before it
# writes anything. Carry on so --check reports the error in a draft pull request.
pins_ok=true
if ! python3 deploy/konflux/oce_pins.py; then
    pins_ok=false
    echo "WARNING: the pins refresh failed; the draft pull request carries the --check output" >&2
fi
for conf in "${confs[@]}"; do
    if ! grep -q '^OCE_UPSTREAM_COMMIT=' "$conf"; then
        echo "ERROR: ${conf} has no OCE_UPSTREAM_COMMIT line" >&2
        exit 1
    fi
    sed -i "s/^OCE_UPSTREAM_COMMIT=.*/OCE_UPSTREAM_COMMIT=${upstream}/" "$conf"
done

# Use the merged workspace lock as-is. Only stage the pair after every
# publication date and integrity has passed. The daily run retries young pins.
controller_ok=true
controller_report=$(python3 deploy/konflux/release-times.py --write 2>&1) || controller_ok=false
if ! $controller_ok; then
    printf 'Controller input refresh failed:\n%s\n' "$controller_report" >&2
    git restore -- "${controller_inputs[@]}"
fi

# Regenerate the Dockerfiles from the recipes and deploy/konflux/bases/. A patch
# that no longer applies fails here; images that assembled before the failure
# keep their rewrite, and the pull request stays a draft with the output while
# the recipe patch gets refreshed in a separate pull request
# (deploy/konflux/recipe-patches/README.md).
assemble_ok=true
assemble_report=$(python3 deploy/konflux/assemble.py 2>&1) || assemble_ok=false
printf '%s\n' "$assemble_report"
if ! $assemble_ok; then
    echo "WARNING: the image assembly failed; the draft pull request carries the assemble output" >&2
fi

existing=$(gh pr list --head "$branch" --base main --state open --json number --jq '.[0].number // empty')

# A failed lookup with no other changes cannot produce a meaningful PR.
if ! $controller_ok && git diff --quiet; then
    if [[ -n $existing && $(gh pr view "$existing" --json isDraft --jq .isDraft) == false ]]; then
        gh pr ready --undo "$existing"
    fi
    exit 1
fi

if git diff --quiet && $assemble_ok && $pins_ok; then
    echo "main ${main} already has the pins for upstream ${upstream}"
    if [[ -n $existing ]]; then
        gh pr close "$existing" --delete-branch --comment "main ${main} already has the pins for upstream ${upstream}."
    fi
    exit 0
fi

check_ok=true
pins_report=$(python3 deploy/konflux/oce_pins.py --check 2>&1) || check_ok=false
printf '%s\n' "$pins_report"
$assemble_ok || check_ok=false
report=$pins_report
if ! $assemble_ok; then
    report=$(printf '%s\n%s\n' "$assemble_report" "$pins_report")
fi

if ! $controller_ok; then
    check_ok=false
    report=$(printf '%s\n%s\n' "$controller_report" "$report")
fi

title="CARRY: RHAI-57800: Refresh the OCE Konflux pins for upstream ${upstream:0:9}"
# Pass the bot identity to this commit only, so a local run leaves the clone's
# configuration alone.
bot=(-c 'user.name=github-actions[bot]' -c 'user.email=41898282+github-actions[bot]@users.noreply.github.com')
git checkout -q -B "$branch"
# A failed assembly with nothing to regenerate still opens the draft pull
# request carrying the output, so the failure is visible instead of a green job.
empty=()
if git diff --quiet; then
    empty=(--allow-empty)
fi
git "${bot[@]}" commit -q -s "${empty[@]}" -m "$title" -m "Generated by ${workflow} on main ${main:0:9}." \
    -- "${confs[@]}" "${dockerfiles[@]}" "${controller_inputs[@]}"
# The bot branch is replaced wholesale; the lease catches anything pushed to it
# since this run fetched. An empty expected SHA requires the ref not to exist.
remote_head=$(git rev-parse --verify --quiet "origin/${branch}" || true)
lease="refs/heads/${branch}:${remote_head}"
git push -q --force-with-lease="$lease" origin "$branch"

body=$(mktemp)
{
    echo "Refreshes the derived OCE Konflux pins and controller inputs on main ${main} and records upstream ${upstream}, so merging this rebuilds both OCE images."
    echo
    if $check_ok; then
        echo '`deploy/konflux/oce_pins.py --check` and image assembly passed. The frozen controller lock and npm publication times satisfy the workspace release-age policy.'
    else
        echo 'The pins, controller inputs or image assembly failed validation. See the output below. The scheduled job retries daily. Refresh incompatible recipe patches separately (deploy/konflux/recipe-patches/README.md).'
        echo
        echo '```'
        # Stay well under the 65536 character limit for pull request bodies.
        printf '%s\n' "${report:0:60000}"
        echo '```'
    fi
    echo
    echo "${workflow} replaces this branch after every push to main, so do not push to it."
} > "$body"

if [[ -z $existing ]]; then
    draft=()
    $check_ok || draft=(--draft)
    gh pr create --base main --head "$branch" --title "$title" --body-file "$body" "${draft[@]}"
else
    gh pr edit "$existing" --title "$title" --body-file "$body"
    is_draft=$(gh pr view "$existing" --json isDraft --jq .isDraft)
    if $check_ok && [[ $is_draft == true ]]; then
        gh pr ready "$existing"
    elif ! $check_ok && [[ $is_draft == false ]]; then
        gh pr ready --undo "$existing"
    fi
fi

# Pushes made with the workflow token start no workflows, but dispatches do, so
# run the pins check on the branch to report it on the pull request.
gh workflow run konflux-oce-pins.yml --ref "$branch"
