"""Record npm publication times for pnpm's offline minimumReleaseAge check."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import urllib.request

import yaml


RECOVERY = """Review the pins-refresh PR at https://github.com/red-hat-data-services/openclaw-enterprise/pulls?q=is%3Apr+is%3Aopen+head%3Akonflux%2Foce-pins-refresh
Retry on main after the blocker clears (also retried daily):
  gh workflow run konflux-oce-pins-refresh.yml -R red-hat-data-services/openclaw-enterprise --ref main
Or on your own branch, regenerate and commit both inputs together:
  python3 deploy/konflux/release-times.py --write
  git add prefetch-input/oce-controller/{pnpm-lock.yaml,release-times.json}"""


def minimum_age(policy):
    minutes = policy["minimumReleaseAge"]
    if (type(minutes) is not int or minutes < 10080
            or policy.get("minimumReleaseAgeStrict") is not True
            or policy.get("minimumReleaseAgeIgnoreMissingTime") is not False):
        raise ValueError("Controller requires strict minimumReleaseAge of at least seven days")
    return timedelta(minutes=minutes)


# Only stable, fully specified npm versions. Never pass a range, tag or glob
# through to pnpm, even if copied verbatim into the downstream file.
PIN = re.compile(r"(?:@[a-z0-9_.-]+/)?[a-z0-9_.-]+@(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field in release-age-approvals.json")
    return fields


def reviewed_pins(policy, approvals, packages):
    exclusions = policy.get("minimumReleaseAgeExclude", [])
    if not isinstance(exclusions, list) or not isinstance(approvals, dict):
        raise ValueError("Expected a list of exclusions and a downstream approval map")
    for pin in [*exclusions, *approvals]:
        if not isinstance(pin, str) or not PIN.fullmatch(pin):
            raise ValueError(f"Expected an exact package@version, got {pin!r}")
    if len(set(exclusions)) != len(exclusions):
        raise ValueError("Duplicate minimumReleaseAgeExclude entry")
    for pin, record in approvals.items():
        if (not isinstance(record, dict) or set(record) != {"integrity", "reason"}
                or not isinstance(record["reason"], str) or not record["reason"].strip()
                or not isinstance(record["integrity"], str)
                or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", record["integrity"])):
            raise ValueError(f"Invalid downstream approval for {pin}: require SHA-512 integrity and reason")
    for pin in exclusions:
        if pin not in packages:
            raise ValueError(f"Unapproved exclusion {pin}: missing from lockfile")
        if pin in approvals and approvals[pin]["integrity"] != packages[pin]["resolution"]["integrity"]:
            raise ValueError(f"Downstream approval integrity mismatch for {pin}")
    # An approval left behind when upstream removes an exclusion has no effect.
    return set(exclusions).intersection(approvals)


def validate_times(name, versions, data, cutoff, age, approved=frozenset()):
    times = {}
    for version, integrity in versions.items():
        if not integrity or data["versions"][version]["dist"]["integrity"] != integrity:
            raise ValueError(f"Registry integrity mismatch for {name}@{version}")
        timestamp = data.get("time", {}).get(version)
        if not timestamp:
            raise ValueError(f"Missing publication time for {name}@{version}")
        published = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if published.tzinfo is None:
            raise ValueError(f"Missing publication timezone for {name}@{version}")
        if published > cutoff + age:
            raise ValueError(f"Future publication time for {name}@{version}")
        # The exception has no effect once the normal cutoff is reached.
        if published > cutoff and f"{name}@{version}" not in approved:
            eligible = (published + age).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            raise ValueError(f"{name}@{version} published {timestamp}, earliest eligible {eligible}")
        times[version] = timestamp
    return times


def lookup(name, versions, cutoff, age, approved):
    if not re.fullmatch(r"(@[a-z0-9_.-]+/)?[a-z0-9_.-]+", name):
        raise ValueError(name)
    url = "https://registry.npmjs.org/" + name.replace("/", "%2f")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                data = json.load(response)
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)
    return name, validate_times(name, versions, data, cutoff, age, approved)


def generate(lock, workspace, approval_file, *, policy_only=False):
    now = datetime.now(timezone.utc)
    policy = yaml.safe_load(workspace)
    age = minimum_age(policy)
    entries = yaml.safe_load(lock)["packages"]
    approvals = json.loads(approval_file, object_pairs_hook=unique_fields)
    approved = reviewed_pins(policy, approvals, entries)
    # This offline check can validate syntax and integrity bindings, but only
    # the registry check and pnpm know whether a release still needs a waiver.
    if policy_only:
        return
    if age > timedelta(days=7):
        approved = set()
    age_policy = {
        "minimumReleaseAge": policy["minimumReleaseAge"],
        "minimumReleaseAgeStrict": True,
        "minimumReleaseAgeIgnoreMissingTime": False,
        "minimumReleaseAgeExclude": sorted(policy.get("minimumReleaseAgeExclude", [])),
    }
    packages = {}
    for key, entry in entries.items():
        name, version = key.rsplit("@", 1)
        packages.setdefault(name, {})[version] = entry["resolution"]["integrity"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        times = dict(pool.map(lambda item: lookup(*item, now - age, age, approved), packages.items()))
    return json.dumps({"sha256": hashlib.sha256(lock).hexdigest(),
                       "agePolicy": age_policy,
                       "approvalsSha256": hashlib.sha256(approval_file).hexdigest(),
                       "times": times}, sort_keys=True, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="refresh both controller inputs")
    mode.add_argument("--check", action="store_true", help="verify both committed inputs")
    mode.add_argument("--check-policy", action="store_true", help="validate workspace policy only")
    args = parser.parse_args()
    target = Path("prefetch-input/oce-controller")
    try:
        workspace = Path("pnpm-workspace.yaml").read_bytes()
        approvals = (target / "release-age-approvals.json").read_bytes()
        lock = Path("pnpm-lock.yaml").read_bytes()
        if args.check_policy:
            generate(lock, workspace, approvals, policy_only=True)
            sys.exit(0)
        stale = args.check and (target / "pnpm-lock.yaml").read_bytes() != lock
        if stale:
            print("Root pnpm-lock.yaml differs from the frozen controller copy after a dependency "
                  "change. Checking whether a refresh is eligible.", file=sys.stderr)
        snapshot = generate(lock, workspace, approvals)
        if args.check:
            if stale or (target / "release-times.json").read_bytes() != snapshot.encode():
                raise ValueError("Frozen controller inputs are stale. Regenerate both files.")
        elif args.write:
            # Finish all registry and policy checks before replacing either input.
            (target / "pnpm-lock.yaml").write_bytes(lock)
            (target / "release-times.json").write_text(snapshot)
        else:
            print(snapshot, end="")
    except (ValueError, KeyError, OSError, yaml.YAMLError) as error:
        sys.exit(f"Controller refresh blocked: {error}\n{RECOVERY}")
