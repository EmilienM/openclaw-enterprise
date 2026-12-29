# OpenClaw source patches

Fork-only patches to the OpenClaw source. The runtime build applies every
`*.patch` in this folder inside the recipe's `openclaw-source` stage, right
after the bridge patches OCE carries in `deploy/runtime/`, and before the
dependency install reads any manifest. `deploy/konflux/assemble.py` includes
the `openclaw-fork-patches` recipe patch only while this folder holds at least
one `*.patch`, so an empty folder removes the whole mechanism from the build.

A stale patch fails the runtime image build with its name. Drop a patch when
OpenClaw main ships what it pins and the source pin
(`deploy/runtime/openclaw-source.json`) moves past it; regenerate one by making
the change on a clean OpenClaw checkout and saving the diff with its header.

| Patch | Drop condition |
| ----- | -------------- |
| `openclaw-cve-2026-12-dependency-pins.patch` | The December 2026 CVE dependency pins (currently `joi` and an npm transitive pin). Drop it when the pinned OpenClaw source itself locks versions with the fixes and the source pin moves past them. |
