#!/usr/bin/env python3
"""Derive the OpenClaw source pins and runtime devtools in the build-args files.

deploy/runtime/openclaw-source.json selects the OpenClaw source the Konflux
images build: the commit, its source archive's SHA-256 and the build
timestamp. This script derives OPENCLAW_COMMIT, OPENCLAW_SOURCE_SHA256 and
OPENCLAW_BUILD_TIMESTAMP from the manifest and writes them to both
build-args.conf files, which the Konflux builds read.
scripts/lib/openclaw-source.ts validates the same manifest at build time.

It also derives HUMMINGBIRD_RUNTIME_DEVTOOLS in the runtime build-args.conf
from deploy/runtime/additional-download-clients.json: a selected cargo needs a
C compiler in the Hummingbird runtime base.

The recipe drift gate is deploy/konflux/assemble.py --check: the committed
Dockerfiles regenerate from the recipes, so an upstream recipe change shows
up as a diff there, not here.

Run from the repository root:

    python3 deploy/konflux/oce_pins.py           # update the derived pins
    python3 deploy/konflux/oce_pins.py --check   # exit 1 if stale
"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path

CONF = Path("deploy/konflux/oce-runtime/build-args.conf")
CONTROLLER_CONF = Path("deploy/konflux/oce-controller/build-args.conf")
CONFS = (CONF, CONTROLLER_CONF)
SOURCE_MANIFEST = "deploy/runtime/openclaw-source.json"
ADDITIONAL_CLIENTS = "deploy/runtime/additional-download-clients.json"
# The OpenClaw source pins the manifest carries: (conf key, manifest field, shape).
# scripts/lib/openclaw-source.ts validates the same shape at build time.
MANIFEST_PINS = [
    ("OPENCLAW_COMMIT", "commit", r"[0-9a-f]{40}"),
    ("OPENCLAW_SOURCE_SHA256", "sourceArchiveSha256", r"[0-9a-f]{64}"),
    (
        "OPENCLAW_BUILD_TIMESTAMP",
        "buildTimestamp",
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
    ),
]
# A selected cargo links through a C compiler, which the Hummingbird runtime
# base does not ship. The recipe's runtime stage fails closed without one.
CARGO_CLIENT = "/opt/devtools/bin/cargo"
DEVTOOLS_KEY = "HUMMINGBIRD_RUNTIME_DEVTOOLS"
DEVTOOLS_VALUE = "gcc glibc-devel"


class RecipeError(Exception):
    """The source manifest no longer matches what this script understands."""


def get_value(content, key):
    m = re.search(rf"^{re.escape(key)}=(.*)$", content, re.MULTILINE)
    return m.group(1).strip() if m else None


def require(content, key):
    value = get_value(content, key)
    if value is None:
        raise RecipeError(f"{key} is missing from a build-args.conf")
    return value


def set_value(content, key, value):
    require(content, key)
    return re.sub(
        rf"^{re.escape(key)}=.*$", f"{key}={value}", content, flags=re.MULTILINE
    )


def manifest_pins(manifest_text):
    """Extract the OpenClaw source pins from deploy/runtime/openclaw-source.json."""
    try:
        manifest = json.loads(manifest_text)
    except json.JSONDecodeError as error:
        raise RecipeError(f"{SOURCE_MANIFEST}: invalid JSON: {error}") from error
    expected = {field for _, field, _ in MANIFEST_PINS}
    if not isinstance(manifest, dict) or set(manifest) != expected:
        found = sorted(manifest) if isinstance(manifest, dict) else manifest
        raise RecipeError(
            f"{SOURCE_MANIFEST}: expected keys {sorted(expected)}, found {found}"
        )
    pins = {}
    for key, field, shape in MANIFEST_PINS:
        value = manifest[field]
        if not isinstance(value, str) or not re.fullmatch(shape, value):
            raise RecipeError(f"{SOURCE_MANIFEST}: invalid {field}: {value!r}")
        pins[key] = value
    # The shape above allows impossible dates; openclaw-source.ts rejects them.
    try:
        datetime.strptime(pins["OPENCLAW_BUILD_TIMESTAMP"], "%Y-%m-%dT%H:%M:%S%z")
    except ValueError as error:
        stamp = pins["OPENCLAW_BUILD_TIMESTAMP"]
        message = f"{SOURCE_MANIFEST}: invalid buildTimestamp: {stamp!r}"
        raise RecipeError(message) from error
    return pins


def devtools_value(clients_text):
    """The runtime base's compiler packages, from the download client selection."""
    try:
        selection = json.loads(clients_text)
    except json.JSONDecodeError as error:
        raise RecipeError(f"{ADDITIONAL_CLIENTS}: invalid JSON: {error}") from error
    if not isinstance(selection, list) or not all(
        isinstance(path, str) for path in selection
    ):
        raise RecipeError(f"{ADDITIONAL_CLIENTS}: expected a list of client paths")
    return DEVTOOLS_VALUE if CARGO_CLIENT in selection else ""


def derive():
    return manifest_pins(Path(SOURCE_MANIFEST).read_text())


def update():
    """Rewrite the derived pins in both build-args.conf files."""
    pins = derive()
    devtools = devtools_value(Path(ADDITIONAL_CLIENTS).read_text())
    for conf in CONFS:
        content = conf.read_text()
        values = dict(pins)
        if conf == CONF:
            values[DEVTOOLS_KEY] = devtools
        for key, value in values.items():
            if get_value(content, key) != value:
                print(f"  {conf}: {key} {get_value(content, key)} -> {value}")
                content = set_value(content, key, value)
        conf.write_text(content)


def check():
    """Return True when both build-args.conf files carry the derived values."""
    pins = derive()
    devtools = devtools_value(Path(ADDITIONAL_CLIENTS).read_text())
    ok = True
    for conf in CONFS:
        content = conf.read_text()
        values = dict(pins)
        if conf == CONF:
            values[DEVTOOLS_KEY] = devtools
        for key, value in values.items():
            if get_value(content, key) != value:
                print(
                    f"ERROR: {conf}: {key}={get_value(content, key)}, expected {value}"
                )
                ok = False
    return ok


def main():
    try:
        if "--check" in sys.argv:
            if not check():
                sys.exit(1)
            print(f"{CONF} and {CONTROLLER_CONF}: pins match the source manifest")
        else:
            update()
    except (RecipeError, OSError) as error:
        print(f"ERROR: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
