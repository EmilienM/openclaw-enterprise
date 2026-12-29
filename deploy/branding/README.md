# Default console theme in this fork

The RedClaw console theme ships in the Konflux-assembled controller image:
`deploy/konflux/recipe-patches/controller/console-theme.patch` copies the
directory into both final controller stages. Build the controller with
`deploy/konflux/build-local.sh oce-controller` (or the Konflux pipeline) to
include it.

The plain recipes build byte-identical to upstream, so a controller built
directly from this checkout serves the upstream default console theme; start
such a controller with `OCC_CONSOLE_THEME_DIR` set explicitly, as the
host-startup example below shows. Deploy the Konflux controller image using
the existing [deployment guides](../../docs/guides/deploy.md). Rebuild and
roll existing API containers to pick up bundle changes; previously built or
upstream images do not acquire this theme automatically.

## Files and selection

`redclaw/` contains `theme.json`, `logo.png`, `favicon.png`, and `touch.png`.
The logo is transparent outside its circular badge. The manifest uses the
[Red Hat brand palette](https://www.redhat.com/en/about/brand/standards/color).
The same artwork applies in Light and Dark. The Dark palette uses charcoal
surfaces, a lighter Red Hat red for primary actions, and blue for links and
keyboard focus. All four files are public assets and must remain free of
credentials.

The console-theme recipe patch installs the directory at
`/etc/openclaw/console-theme` in both final controller stages and sets
`OCC_CONSOLE_THEME_DIR` to that absolute path. The existing API startup loader
validates it once before listening. Files are root-owned and readable by the
image's nonroot user; the theme requires no writable container storage.
Workers and bootstrap commands share the image but do not load the theme.

For a controller started directly on the host, set the directory explicitly:

```sh
OCC_CONSOLE_THEME_DIR="$(pwd)/deploy/branding/redclaw" \
  node apps/controller/src/server.mjs
```

Keep the rest of the selected development configuration in place. The
[theme reference](../../docs/reference/console/theming.md) owns formats, limits,
and validation. The [customization guide](../../docs/guides/deploy/console-theme.md)
explains replacement bundles with Compose and Helm. An explicit replacement
directory or a ConfigMap mounted over the image directory takes precedence.
Restart the API after replacement; invalid replacements stop startup.
To restore this fork's default, remove the override and recreate the API from
the fork image. An empty variable is invalid; removing a container override
restores the image's environment default.

## Carrying upstream updates

Keep edits confined to this directory and the Konflux assembly's
console-theme recipe patch. Do not patch the console, theme loader, Compose
configuration, Helm templates, or upstream documentation for branding.
Document fork behavior on this page; lines added to upstream pages conflict
with upstream edits during the downstream sync. Merge upstream normally and
regenerate the recipe patch if the final stages move (the procedure lives in
[recipe-patches/README.md](../konflux/recipe-patches/README.md)). Changes to
the upstream theme schema or image recipe need review; a newly introduced
controller image target must include the bundle and its environment default
too.

After an update, start a container from the assembled Konflux controller
image through the normal PostgreSQL-backed development stack, with no theme
override or mount. Run:

```sh
docker exec -i "$CONTROLLER_CONTAINER" node --input-type=module \
  < deploy/branding/verify-image.mjs
```

The verifier checks the image default, public HTML and CSS for both palettes,
exact image bytes, private manifest refusal, and unchanged API JSON errors.
Open **Settings → Browser preferences** and check **Light**, **Dark**, and
**System** with the device set to Dark. Check primary actions, links, keyboard
focus rings, and status messages. Also check a deliberate operator replacement
and refusal of an invalid bundle. Before merging image
recipe changes, complete the repository's
[native image verification](../../.agents/skills/local-dev/references/image-version-verification.md).
Local single-architecture checks do not replace that workflow. Publishing images
and updating deployed image references are separate release steps.
