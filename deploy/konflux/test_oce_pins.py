import base64
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("oce_pins", HERE / "oce_pins.py")
pins = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pins)


release_spec = importlib.util.spec_from_file_location("release_times", HERE / "release-times.py")
release_times = importlib.util.module_from_spec(release_spec)
release_spec.loader.exec_module(release_times)


class ControllerReleaseAgeTests(unittest.TestCase):
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    policy = {
        "minimumReleaseAge": 10080,
        "minimumReleaseAgeStrict": True,
        "minimumReleaseAgeIgnoreMissingTime": False,
    }

    def test_age_boundary_and_integrity(self):
        cutoff = self.now - release_times.minimum_age(self.policy)
        versions = {"1.0.0": "sha512-example"}
        metadata = {"versions": {"1.0.0": {"dist": {"integrity": "sha512-example"}}}}
        dates = {"1.0.0": "2026-12-07T12:00:00.000Z"}
        metadata["time"] = dates
        self.assertEqual(release_times.validate_times("pkg", versions, metadata, cutoff, timedelta(days=7)), dates)
        with self.assertRaisesRegex(ValueError, "integrity"):
            release_times.validate_times("pkg", {"1.0.0": "sha512-other"}, metadata, cutoff, timedelta(days=7))
        for invalid in ({}, {"1.0.0": "2026-12-07T12:00:00.001Z"}, {"1.0.0": "invalid"}):
            with self.subTest(times=invalid), self.assertRaises(ValueError):
                release_times.validate_times("pkg", versions, dict(metadata, time=invalid), cutoff, timedelta(days=7))

    def test_cross_spawn_eligibility(self):
        data = {"versions": {"7.1.2": {"dist": {"integrity": "sha512-example"}}},
                "time": {"7.1.2": "2026-11-29T03:57:00.653Z"}}
        args = ("cross-spawn", {"7.1.2": "sha512-example"}, data)
        cutoff = datetime.fromisoformat(data["time"]["7.1.2"])
        with self.assertRaisesRegex(ValueError, r"cross-spawn@7.1.2.*earliest eligible 2026-12-06T03:57:00.653000Z"):
            release_times.validate_times(*args, cutoff - timedelta(milliseconds=1), timedelta(days=7))
        self.assertEqual(release_times.validate_times(*args, cutoff, timedelta(days=7)), data["time"])

    def test_stricter_policy_is_honored_and_relaxations_are_rejected(self):
        stricter = dict(self.policy, minimumReleaseAge=11520)
        self.assertEqual(release_times.minimum_age(stricter), timedelta(days=8))
        for change in (
            {"minimumReleaseAge": 10079},
            {"minimumReleaseAgeStrict": False},
            {"minimumReleaseAgeIgnoreMissingTime": True},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                release_times.minimum_age(self.policy | change)

    def test_generator_rejects_unused_exclusion(self):
        policy = self.policy | {"minimumReleaseAgeExclude": ["cross-spawn@7.1.2"]}
        lock = b"packages: {}"
        with self.assertRaisesRegex(ValueError, "Unapproved.*cross-spawn"):
            release_times.generate(lock, json.dumps(policy).encode(), b"{}")

    def test_downstream_review_cli(self):
        pin = "cross-spawn@7.1.2"
        sri = "sha512-" + base64.b64encode(bytes(64)).decode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "prefetch-input/oce-controller"
            target.mkdir(parents=True)
            workspace = root / "pnpm-workspace.yaml"
            workspace.write_text(json.dumps(self.policy | {"minimumReleaseAgeExclude": [pin]}))
            lock = {"packages": {pin: {"resolution": {"integrity": sri}}}}
            (root / "pnpm-lock.yaml").write_text(json.dumps(lock))
            approvals = target / "release-age-approvals.json"
            record = {"integrity": sri, "reason": "CVE regression fixture"}
            cmd = [sys.executable, HERE / "release-times.py", "--check-policy"]
            approvals.write_text("{}")
            # Offline policy validation cannot tell whether the release has aged out.
            subprocess.run(cmd, cwd=root, check=True)
            approvals.write_text(json.dumps({pin: record}))
            subprocess.run(cmd, cwd=root, check=True)
            for change in ({"minimumReleaseAge": 0},
                           {"minimumReleaseAgeIgnoreMissingTime": True}, {"minimumReleaseAgeStrict": False}):
                workspace.write_text(json.dumps(self.policy | {"minimumReleaseAgeExclude": [pin]} | change))
                with self.subTest(change=change):
                    result = subprocess.run(cmd, cwd=root, capture_output=True)
                    self.assertNotEqual(result.returncode, 0)

    def test_workspace_edits_and_natural_eligibility(self):
        pin = "cross-spawn@7.1.2"
        sri = "sha512-" + base64.b64encode(bytes(64)).decode()
        lock = json.dumps({"packages": {pin: {"resolution": {"integrity": sri}}}}).encode()
        metadata = {"versions": {"7.1.2": {"dist": {"integrity": sri}}},
                    "time": {"7.1.2": "2026-11-29T03:57:00.653Z"}}
        workspace = json.dumps(self.policy | {"minimumReleaseAgeExclude": [pin]}).encode()
        eligible = datetime.fromisoformat("2026-12-06T03:57:00.653Z")

        def snapshot(now, source=workspace, approvals=b"{}"):
            with patch.object(release_times, "datetime", wraps=datetime) as clock, patch.object(
                release_times.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(metadata).encode())
            ):
                clock.now.return_value = now
                return release_times.generate(lock, source, approvals)

        with self.assertRaisesRegex(ValueError, "cross-spawn@7.1.2.*earliest eligible"):
            snapshot(eligible - timedelta(milliseconds=1))
        normal = snapshot(eligible)
        self.assertEqual(json.loads(normal)["times"]["cross-spawn"], metadata["time"])
        edited = json.dumps({"packages": ["apps/*"], **json.loads(workspace)}, indent=2).encode()
        self.assertEqual(snapshot(eligible, edited + b"\n# unrelated edit"), normal)
        stricter = workspace.replace(b"10080", b"11520")
        approved = json.dumps({pin: {"reason": "security fix", "integrity": sri}}).encode()
        with self.assertRaisesRegex(ValueError, "earliest eligible"):
            snapshot(eligible, stricter, approved)
        self.assertNotEqual(snapshot(eligible + timedelta(days=1), stricter), normal)

    def test_exact_approval_only_waives_age(self):
        name, version = "@example/driver", "1.2.3"
        pin = f"{name}@{version}"
        digest = "sha512-" + base64.b64encode(bytes(64)).decode()
        record = {"integrity": digest, "reason": "Emergency fix RHAI-123"}
        lock = json.dumps({"packages": {pin: {"resolution": {"integrity": digest}}}}).encode()
        metadata = {"versions": {version: {"dist": {"integrity": digest}}}, "time": {}}

        def refresh(exclusions, approvals):
            workspace = json.dumps(self.policy | {"minimumReleaseAgeExclude": exclusions}).encode()
            with patch.object(release_times.urllib.request, "urlopen",
                              return_value=io.BytesIO(json.dumps(metadata).encode())):
                return json.loads(release_times.generate(lock, workspace, json.dumps(approvals).encode()))

        published = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        metadata["time"][version] = published
        snapshot = refresh([pin], {pin: record})
        self.assertEqual(snapshot["times"][name][version], published)
        for exclusions, approvals in (
            ([pin], {}), ([], {pin: record}), ([pin], {pin: dict(record, integrity="sha512-" + "A" * 85 + "Q==")}),
            ([pin], {pin: dict(record, reason="")}), ([pin, pin], {pin: record}),
            ([pin], {pin.replace("1.2.3", "1.2.4"): record}),
        ):
            with self.subTest(exclusions=exclusions, approvals=approvals), self.assertRaises(ValueError):
                refresh(exclusions, approvals)
        for bad in ("*", name, name + "@*", name + "@^1.2.3", "pkg@1.x", "pkg@latest"):
            with self.subTest(pin=bad), self.assertRaises(ValueError):
                refresh([bad], {bad: record})
        for invalid in ({}, {version: "invalid"}, {version: "2999-01-01T00:00:00Z"}):
            metadata["time"] = invalid
            with self.subTest(times=invalid), self.assertRaises(ValueError):
                refresh([pin], {pin: record})
        metadata["time"] = {version: published}
        metadata["versions"][version]["dist"]["integrity"] = "sha512-other"
        with self.assertRaisesRegex(ValueError, "integrity"):
            refresh([pin], {pin: record})


class ControllerBootstrapTests(unittest.TestCase):
    def test_npm_bootstrap_matches_controller_pins(self):
        root = HERE.parents[1]
        shim = root / "prefetch-input/oce-controller/npm"
        tools = json.loads((shim / "package.json").read_text())["dependencies"]
        packages = json.loads((shim / "package-lock.json").read_text())["packages"]
        self.assertEqual(set(tools), {"corepack", "pnpm"})
        self.assertEqual(packages[""]["dependencies"], tools)
        for tool, version in tools.items():
            entry = packages[f"node_modules/{tool}"]
            self.assertEqual(entry["version"], version)
            self.assertTrue(entry["integrity"].startswith("sha512-"))
        integrity = packages["node_modules/pnpm"]["integrity"]
        digest = base64.b64decode(integrity.removeprefix("sha512-"), validate=True).hex()
        manager = json.loads((root / "package.json").read_text())["packageManager"]
        self.assertEqual(manager, f"pnpm@{tools['pnpm']}+sha512.{digest}")
        args = (HERE / "oce-controller/build-args.conf").read_text().splitlines()
        self.assertIn(f"PNPM_OCE_VERSION={tools['pnpm']}", args)
        self.assertIn(f"PNPM_OCE_SHA512={digest}", args)
        stages = (HERE / "bases/oce-controller.stages").read_text().splitlines()
        self.assertIn(f"ARG COREPACK_VERSION={tools['corepack']}", stages)


def manifest(commit="a" * 40, sha256="b" * 64, timestamp="2026-10-23T16:16:05Z"):
    fields = f'"commit": "{commit}", "sourceArchiveSha256": "{sha256}"'
    return f'{{{fields}, "buildTimestamp": "{timestamp}"}}'


CONF = (
    "OCE_UPSTREAM_COMMIT=" + "c" * 40 + "\n"
    "OPENCLAW_COMMIT={commit}\n"
    "OPENCLAW_SOURCE_SHA256={sha256}\n"
    "OPENCLAW_BUILD_TIMESTAMP={timestamp}\n"
    "HUMMINGBIRD_RUNTIME_DEVTOOLS={devtools}\n"
)


class ManifestPinsTests(unittest.TestCase):
    def test_extracts_manifest_pins(self):
        found = pins.manifest_pins(manifest())
        self.assertEqual(found["OPENCLAW_COMMIT"], "a" * 40)
        self.assertEqual(found["OPENCLAW_SOURCE_SHA256"], "b" * 64)
        self.assertEqual(found["OPENCLAW_BUILD_TIMESTAMP"], "2026-10-23T16:16:05Z")

    def test_rejects_unexpected_keys(self):
        with self.assertRaises(pins.RecipeError):
            pins.manifest_pins('{"commit": "%s"}' % ("a" * 40))

    def test_rejects_extra_keys(self):
        with self.assertRaises(pins.RecipeError):
            pins.manifest_pins(manifest()[:-1] + ', "extra": 1}')

    def test_rejects_a_non_object(self):
        for body in ("[]", "42", "null"):
            with self.assertRaises(pins.RecipeError):
                pins.manifest_pins(body)

    def test_rejects_a_malformed_value(self):
        with self.assertRaises(pins.RecipeError):
            pins.manifest_pins(manifest(commit="not-a-commit"))

    def test_rejects_a_malformed_timestamp(self):
        with self.assertRaises(pins.RecipeError):
            pins.manifest_pins(manifest(timestamp="2026-10-23 16:16:05"))

    def test_rejects_an_impossible_timestamp(self):
        with self.assertRaises(pins.RecipeError):
            pins.manifest_pins(manifest(timestamp="2026-02-31T16:16:05Z"))

    def test_rejects_a_non_string_field(self):
        with self.assertRaises(pins.RecipeError):
            body = '{"commit": 42, "sourceArchiveSha256": "%s"'
            body += ', "buildTimestamp": "2026-10-23T16:16:05Z"}'
            pins.manifest_pins(body % ("b" * 64))

    def test_rejects_invalid_json(self):
        with self.assertRaises(pins.RecipeError):
            pins.manifest_pins("not json")


class ConfsTests(unittest.TestCase):
    """update() writes the manifest pins to both confs; --check verifies them."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        cwd = os.getcwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, cwd)
        for conf in pins.CONFS:
            conf.parent.mkdir(parents=True, exist_ok=True)
        self.write_confs()
        manifest_path = Path(pins.SOURCE_MANIFEST)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(manifest())
        clients_path = Path(pins.ADDITIONAL_CLIENTS)
        clients_path.parent.mkdir(parents=True, exist_ok=True)
        clients_path.write_text("[]")

    def write_confs(self):
        stale = CONF.format(
            commit="0" * 40,
            sha256="0" * 64,
            timestamp="2020-01-01T00:00:00Z",
            devtools="stale",
        )
        pins.CONF.write_text(stale)
        # The controller build-args.conf carries no devtools key.
        pins.CONTROLLER_CONF.write_text(
            "\n".join(
                line
                for line in stale.splitlines()
                if not line.startswith(pins.DEVTOOLS_KEY + "=")
            )
            + "\n"
        )

    def test_update_writes_the_manifest_pins_to_both_confs(self):
        pins.update()
        for conf in pins.CONFS:
            content = conf.read_text()
            self.assertEqual(pins.get_value(content, "OPENCLAW_COMMIT"), "a" * 40)
            self.assertEqual(
                pins.get_value(content, "OPENCLAW_SOURCE_SHA256"), "b" * 64
            )
            self.assertEqual(
                pins.get_value(content, "OPENCLAW_BUILD_TIMESTAMP"),
                "2026-10-23T16:16:05Z",
            )

    def test_update_writes_no_devtools_without_cargo(self):
        pins.update()
        content = pins.CONF.read_text()
        self.assertEqual(pins.get_value(content, pins.DEVTOOLS_KEY), "")
        controller = pins.CONTROLLER_CONF.read_text()
        self.assertIsNone(pins.get_value(controller, pins.DEVTOOLS_KEY))

    def test_update_writes_the_compiler_packages_when_cargo_is_selected(self):
        Path(pins.ADDITIONAL_CLIENTS).write_text('["/opt/devtools/bin/cargo"]')
        pins.update()
        content = pins.CONF.read_text()
        self.assertEqual(pins.get_value(content, pins.DEVTOOLS_KEY), "gcc glibc-devel")

    def test_devtools_rejects_a_non_list_selection(self):
        with self.assertRaises(pins.RecipeError):
            pins.devtools_value('{"cargo": true}')

    def test_check_fails_when_the_devtools_value_is_stale(self):
        pins.update()
        Path(pins.ADDITIONAL_CLIENTS).write_text('["/opt/devtools/bin/cargo"]')
        self.assertFalse(pins.check())

    def test_update_leaves_other_keys_alone(self):
        pins.update()
        for conf in pins.CONFS:
            self.assertEqual(
                pins.get_value(conf.read_text(), "OCE_UPSTREAM_COMMIT"), "c" * 40
            )

    def test_check_passes_when_the_confs_match(self):
        pins.update()
        self.assertTrue(pins.check())

    def test_check_fails_when_a_conf_is_stale(self):
        pins.update()
        stale = pins.CONTROLLER_CONF
        stale.write_text(stale.read_text().replace("a" * 40, "d" * 40))
        self.assertFalse(pins.check())

    def test_check_fails_when_a_pin_is_missing(self):
        pins.update()
        content = pins.CONF.read_text()
        kept = [
            line
            for line in content.splitlines()
            if not line.startswith("OPENCLAW_COMMIT=")
        ]
        pins.CONF.write_text("\n".join(kept) + "\n")
        self.assertFalse(pins.check())


if __name__ == "__main__":
    unittest.main()
