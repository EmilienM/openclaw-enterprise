#!/bin/bash
# Run from the dependency stage with a fresh store and no network.
set -euo pipefail
work=$(mktemp -d)
cp pnpm-workspace.yaml "$work/workspace.yaml"
trap 'cp "$work/workspace.yaml" pnpm-workspace.yaml; rm -rf "$work"' EXIT
# pnpm 11 probes abbreviated registry metadata even with --offline.
# Use a closed loopback endpoint so only the full local cache can answer.
export PNPM_CONFIG_FETCH_RETRIES=0 PNPM_CONFIG_REGISTRY=http://127.0.0.1:1/
export XDG_CACHE_HOME="$work/cache" PNPM_CONFIG_TRUST_LOCKFILE=false
mkdir "$work/import"
node --input-type=module - "$work" <<'JS'
import { execFileSync } from 'node:child_process'
import { isDeepStrictEqual } from 'node:util'
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'

const work = process.argv[2]
const { sha256, agePolicy, approvalsSha256, times } = JSON.parse(readFileSync('/tmp/release-times.json'))
for (const [path, expected] of [
  ['pnpm-lock.yaml', sha256],
  ['/tmp/release-age-approvals.json', approvalsSha256],
]) {
  if (createHash('sha256').update(readFileSync(path)).digest('hex') !== expected) {
    throw Error(path + ' changed. Review the controller pins-refresh PR or run python3 deploy/konflux/release-times.py --write')
  }
}
// Compare pnpm's effective settings, ignoring unrelated workspace edits.
function readPolicy() {
  const config = JSON.parse(execFileSync('pnpm', ['config', 'list', '--json']))
  if (config.trustLockfile !== false || !Number.isSafeInteger(config.minimumReleaseAge) ||
      config.minimumReleaseAge < 10080 || config.minimumReleaseAgeStrict !== true ||
      config.minimumReleaseAgeIgnoreMissingTime !== false) {
    throw Error('Expected strict pnpm release-age checks with lockfile trust disabled')
  }
  return {
    minimumReleaseAge: config.minimumReleaseAge,
    minimumReleaseAgeStrict: config.minimumReleaseAgeStrict,
    minimumReleaseAgeIgnoreMissingTime: config.minimumReleaseAgeIgnoreMissingTime,
    minimumReleaseAgeExclude: (config.minimumReleaseAgeExclude ?? []).sort(),
  }
}
if (!isDeepStrictEqual(readPolicy(), agePolicy)) {
  throw Error('Release-age policy changed. Run python3 deploy/konflux/release-times.py --write')
}
// Unapproved pins must pass pnpm's normal age check even if upstream excludes
// them. Never add a downstream-only exception or waive a stricter minimum.
const approvals = JSON.parse(readFileSync('/tmp/release-age-approvals.json'))
const allowed = agePolicy.minimumReleaseAgeExclude.filter(pin =>
  agePolicy.minimumReleaseAge === 10080 && Object.hasOwn(approvals, pin))
if (allowed.length !== agePolicy.minimumReleaseAgeExclude.length) {
  execFileSync('pnpm', ['config', 'set', '--location=project', '--json', 'minimumReleaseAgeExclude', JSON.stringify(allowed)])
  if (!isDeepStrictEqual(readPolicy(), { ...agePolicy, minimumReleaseAgeExclude: allowed })) {
    throw Error('Could not restrict pnpm exclusions to reviewed upstream versions')
  }
}
// Seed only npm time fields in pnpm 11's metadata cache. pnpm itself
// must verify the original lockfile before recording a policy result.
for (const [name, time] of Object.entries(times)) {
  if (!/^(@[a-z0-9_.-]+\/)?[a-z0-9_.-]+$/.test(name)) throw Error('Invalid package name')
  const path = work + '/cache/pnpm/v11/metadata-full/127.0.0.1+1/' + name + '.jsonl'
  mkdirSync(dirname(path), { recursive: true })
  writeFileSync(path, '{}\n' + JSON.stringify({ time }))
}
const config = JSON.parse(readFileSync('/prefetch/output/.build-config.json'))
const locks = config.project_files.filter(f => f.abspath.endsWith('/pnpm-lock.yaml'))
if (locks.length !== 1) throw Error('Expected one Hermeto pnpm lockfile')
writeFileSync(work + '/import/pnpm-lock.yaml', locks[0].template)
JS
# Only the isolated import uses Hermeto's rewritten tarball URLs.
(
    cd "$work/import"
    echo '{"private":true}' >package.json
    echo 'packages: []' >pnpm-workspace.yaml
    PNPM_CONFIG_REGISTRY=file:///prefetch/output/deps/pnpm/npm/ PNPM_CONFIG_TRUST_LOCKFILE=true XDG_CACHE_HOME="$work/seed" \
        pnpm fetch --offline --prod --no-optional --ignore-scripts --store-dir="$work/store"
)
pnpm install --offline --frozen-lockfile --prod --no-optional --ignore-scripts --store-dir="$work/store"
