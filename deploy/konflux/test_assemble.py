import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("assemble", HERE / "assemble.py")
assemble = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(assemble)

RECIPE = (
    "ARG OPENCLAW_COMMIT\n"
    "ARG RECIPE_LEADING=seed\n"
    "FROM base AS build\n"
    "RUN recipe-body\n"
)

ARGS = (
    "ARG HI_RUNTIME=registry.access.redhat.com/hi/nodejs:24@sha256:{runtime}\n"
    "ARG HI_BUILDER=registry.access.redhat.com/hi/nodejs:24-builder@sha256:{builder}\n"
    "ARG OCE_COMMIT\n"
    "ARG OCC_BUILD_REVISION=${{OCE_COMMIT}}\n"
)
STAGES = "FROM ${HI_BUILDER} AS hummingbird-build-base\nRUN stages-body\n\n"
TAIL = "FROM runtime AS konflux-oce-runtime\nUSER node\n"

SEED_DIGEST = "1" * 64
COMMITTED_DIGEST = "2" * 64


def git_patch(path, old, new, base=RECIPE):
    """Build a real git patch that replaces old with new in base."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        a_side = root / "a" / path
        b_side = root / "b" / path
        a_side.parent.mkdir(parents=True)
        b_side.parent.mkdir(parents=True)
        a_side.write_text(base)
        b_side.write_text(base.replace(old, new, 1))
        result = subprocess.run(
            ["git", "diff", "--no-index", "--no-color", f"a/{path}", f"b/{path}"],
            cwd=directory,
            capture_output=True,
            text=True,
            check=False,
        )
    assert result.returncode == 1, result.stderr
    # The --no-index paths are doubled (a/a/<path>); collapse them to a/<path>.
    return result.stdout.replace(f"a/a/{path}", f"a/{path}").replace(
        f"b/b/{path}", f"b/{path}"
    )


class AssemblyFixture(unittest.TestCase):
    """A synthetic assembly tree: recipes, bases, patches and outputs."""

    image = "oce-runtime"
    recipe_path = Path("deploy/runtime/Dockerfile")
    output_path = Path("deploy/docker/Dockerfile.konflux.oce-runtime")
    patch_dir = Path("deploy/konflux/recipe-patches/runtime")

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        cwd = os.getcwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, cwd)
        if str(self.recipe_path.parent) != ".":
            self.recipe_path.parent.mkdir(parents=True)
        self.recipe_path.write_text(RECIPE)
        self.output_path.parent.mkdir(parents=True)
        bases = Path("deploy/konflux/bases")
        bases.mkdir(parents=True)
        for name in ("oce-runtime", "oce-controller"):
            (bases / f"{name}.args").write_text(
                ARGS.format(runtime=SEED_DIGEST, builder=SEED_DIGEST)
            )
            (bases / f"{name}.stages").write_text(STAGES)
            (bases / f"{name}.tail").write_text(TAIL)
        self.patch_dir.mkdir(parents=True)

    def patch(self, name, content):
        (self.patch_dir / name).write_text(content)

    def generated(self, image=None):
        return assemble.render(image or self.image, None)


class CompositionTests(AssemblyFixture):
    def test_sections_compose_in_order(self):
        output = self.generated()
        lead = output.index("ARG OPENCLAW_COMMIT\n")
        args = output.index("ARG HI_RUNTIME=")
        stages = output.index("AS hummingbird-build-base")
        body = output.index("FROM base AS build")
        tail = output.index("FROM runtime AS konflux-oce-runtime")
        self.assertLess(args, lead)
        self.assertLess(lead, stages)
        self.assertLess(stages, body)
        self.assertLess(body, tail)
        self.assertTrue(output.endswith("USER node\n"))
        # The recipe's leading lines (ARGs and comments) stay above the stages.
        self.assertLess(output.index("ARG RECIPE_LEADING"), stages)

    def test_a_stageless_tail_continues_the_expected_final_stage(self):
        # The runtime tail opens no stage, so its labels land on the recipe's
        # last stage. Upstream appending another stage must fail the assembly
        # rather than ship that stage with the fork labels.
        tail = Path("deploy/konflux/bases/oce-runtime.tail")
        tail.write_text("# Fork labels.\nLABEL name=x\n")
        self.recipe_path.write_text(RECIPE + "FROM build AS runtime\nRUN final\n")
        self.assertTrue(
            self.generated().endswith("RUN final\n# Fork labels.\nLABEL name=x\n")
        )
        self.recipe_path.write_text(
            RECIPE + "FROM build AS runtime\nRUN final\nFROM runtime AS debug\n"
        )
        with self.assertRaisesRegex(
            assemble.AssemblyError, "expected 'runtime', found 'debug'"
        ):
            self.generated()
        # A comment-only tail adds no instructions and needs no stage check.
        tail.write_text("# Intentionally empty.\n")
        self.generated()

    def test_recipe_body_keeps_its_from_line(self):
        output = self.generated()
        self.assertIn("FROM base AS build\nRUN recipe-body\n", output)

    def test_a_recipe_with_a_parser_directive_is_rejected(self):
        # Placed after the fork's ARG lines, BuildKit would ignore a directive
        # silently, so the assembly refuses recipes carrying one instead.
        # Docker resolves the key case-insensitively, with whitespace allowed.
        for directive in (
            "# syntax=docker/dockerfile:1",
            "# Syntax = docker/dockerfile:1",
            "# Check = error=true",
            "#\tescape  =  `",
        ):
            with self.subTest(directive=directive):
                self.recipe_path.write_text(directive + "\n" + RECIPE)
                with self.assertRaisesRegex(assemble.AssemblyError, "parser directive"):
                    self.generated()

    def test_a_section_without_a_trailing_newline_is_rejected(self):
        # A missing newline would glue two sections together, changing an
        # instruction that pure-text --check cannot gate.
        Path("deploy/konflux/bases/oce-runtime.stages").write_text(STAGES.rstrip("\n"))
        with self.assertRaisesRegex(assemble.AssemblyError, "must end with a newline"):
            self.generated()


class PatchTests(AssemblyFixture):
    def test_patches_are_applied(self):
        self.patch(
            "a.patch",
            git_patch(
                str(self.recipe_path),
                "ARG RECIPE_LEADING=seed",
                "ARG RECIPE_LEADING=patched",
            ),
        )
        output = self.generated()
        self.assertIn("ARG RECIPE_LEADING=patched\n", output)
        self.assertNotIn("ARG RECIPE_LEADING=seed\n", output)

    def test_patches_apply_in_sorted_order(self):
        # The second patch builds on the first one's edit; the order holds only
        # when the generator sorts the patches by name.
        intermediate = RECIPE.replace(
            "ARG RECIPE_LEADING=seed", "ARG RECIPE_LEADING=a", 1
        )
        self.patch(
            "b-second.patch",
            git_patch(
                str(self.recipe_path),
                "ARG RECIPE_LEADING=a",
                "ARG RECIPE_LEADING=a-b",
                base=intermediate,
            ),
        )
        self.patch(
            "a-first.patch",
            git_patch(
                str(self.recipe_path), "ARG RECIPE_LEADING=seed", "ARG RECIPE_LEADING=a"
            ),
        )
        output = self.generated()
        self.assertIn("ARG RECIPE_LEADING=a-b\n", output)

    def test_a_stale_patch_fails_and_names_it(self):
        # The stale patch edits a line the recipe does not carry, so git apply fails.
        self.patch(
            "stale.patch",
            git_patch(
                str(self.recipe_path),
                "ARG MISSING=nope",
                "ARG MISSING=yes",
                base="ARG OPENCLAW_COMMIT\nARG MISSING=nope\n",
            ),
        )
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = assemble.main(["--check", self.image])
        self.assertEqual(code, 1)
        self.assertIn("stale.patch", buffer.getvalue())

    def test_a_patch_touching_another_file_fails_and_names_it(self):
        # Only the recipe reaches the output; a patch that also touches another
        # file would apply cleanly and its extra content would silently vanish.
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            target = repo / self.recipe_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(RECIPE)
            env_git = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
            subprocess.run(["git", "init", "-q", "."], cwd=directory, check=True)
            subprocess.run(
                ["git", "add", str(self.recipe_path)], cwd=directory, check=True
            )
            subprocess.run(
                env_git + ["commit", "-qm", "base"], cwd=directory, check=True
            )
            target.write_text(RECIPE + "# patched\n")
            (repo / "extra.txt").write_text("stray content\n")
            subprocess.run(["git", "add", "-A"], cwd=directory, check=True)
            result = subprocess.run(
                ["git", "diff", "--cached"],
                cwd=directory,
                capture_output=True,
                text=True,
                check=True,
            )
        self.patch("stray.patch", result.stdout)
        with self.assertRaisesRegex(assemble.AssemblyError, "stray.patch"):
            self.generated()

    def test_conditional_patch_is_skipped_when_its_directory_is_empty(self):
        self.patch(
            "openclaw-fork-patches.patch",
            git_patch(
                str(self.recipe_path),
                "ARG RECIPE_LEADING=seed",
                "ARG RECIPE_LEADING=patched",
            ),
        )
        Path("deploy/konflux/openclaw-patches").mkdir(parents=True)
        output = self.generated()
        self.assertIn("ARG RECIPE_LEADING=seed\n", output)

    def test_conditional_patch_applies_when_its_directory_holds_a_patch(self):
        self.patch(
            "openclaw-fork-patches.patch",
            git_patch(
                str(self.recipe_path),
                "ARG RECIPE_LEADING=seed",
                "ARG RECIPE_LEADING=patched",
            ),
        )
        source = Path("deploy/konflux/openclaw-patches")
        source.mkdir(parents=True)
        (source / "carry.patch").write_text("whatever\n")
        output = self.generated()
        self.assertIn("ARG RECIPE_LEADING=patched\n", output)


class ControllerPatchTests(PatchTests):
    image = "oce-controller"
    recipe_path = Path("Dockerfile")
    output_path = Path("deploy/docker/Dockerfile.konflux.oce-controller")
    patch_dir = Path("deploy/konflux/recipe-patches/controller")

    def test_conditional_patch_is_skipped_when_its_directory_is_empty(self):
        self.patch(
            "context-patches.patch",
            git_patch(
                str(self.recipe_path),
                "ARG RECIPE_LEADING=seed",
                "ARG RECIPE_LEADING=patched",
            ),
        )
        Path("deploy/konflux/patches").mkdir(parents=True)
        output = self.generated()
        self.assertIn("ARG RECIPE_LEADING=seed\n", output)

    def test_conditional_patch_applies_when_its_directory_holds_a_patch(self):
        self.patch(
            "context-patches.patch",
            git_patch(
                str(self.recipe_path),
                "ARG RECIPE_LEADING=seed",
                "ARG RECIPE_LEADING=patched",
            ),
        )
        source = Path("deploy/konflux/patches")
        source.mkdir(parents=True)
        Path("package.json").write_text('{"private":true}\n')
        (source / "carry.patch").write_text(
            git_patch("package.json", "true", "false", base='{"private":true}\n')
        )
        output = self.generated()
        self.assertIn("ARG RECIPE_LEADING=patched\n", output)

    def test_context_patches_reject_frozen_inputs_even_in_a_mixed_patch(self):
        source = Path("deploy/konflux/patches")
        source.mkdir(parents=True)
        Path("package.json").write_text("old\n")
        for name in ("pnpm-lock.yaml", "pnpm-workspace.yaml", "other/package.json"):
            with self.subTest(name=name):
                target = Path(name)
                target.parent.mkdir(exist_ok=True)
                target.write_text("old\n")
                (source / "carry.patch").write_text(
                    git_patch("package.json", "old", "new", base="old\n")
                    + git_patch(name, "old", "new", base="old\n")
                )
                with self.assertRaises(assemble.AssemblyError) as error:
                    self.generated()
                self.assertIn("carry.patch", str(error.exception))
                self.assertIn(name, str(error.exception))

    def test_context_patches_apply_in_order_without_editing_checkout(self):
        source = Path("deploy/konflux/patches")
        source.mkdir(parents=True)
        target = Path("apps/controller/package.json")
        target.parent.mkdir(parents=True)
        target.write_text("old\n")
        (source / "02.patch").write_text(
            git_patch(str(target), "middle", "new", base="middle\n")
        )
        with self.assertRaisesRegex(assemble.AssemblyError, "02.patch"):
            self.generated()
        (source / "01.patch").write_text(
            git_patch(str(target), "old", "middle", base="old\n")
        )
        self.generated()
        self.assertEqual(target.read_text(), "old\n")


class DigestRoundTripTests(AssemblyFixture):
    def test_committed_digests_win_over_the_seeds(self):
        committed = (
            ARGS.format(runtime=COMMITTED_DIGEST, builder=COMMITTED_DIGEST)
            + "FROM base AS build\nRUN recipe-body\n"
        )
        output = assemble.render(self.image, committed)
        self.assertIn(COMMITTED_DIGEST, output)
        self.assertNotIn(SEED_DIGEST, output)

    def test_missing_committed_output_keeps_the_seeds(self):
        output = self.generated()
        self.assertIn(SEED_DIGEST, output)

    def test_a_changed_base_reference_in_the_seeds_lands(self):
        # MintMaker bumps only the digest, so the round trip carries the
        # committed value. A seed pointing at a different registry, repository
        # or tag is an intentional base change; it must not be overridden.
        committed = (
            ARGS.format(runtime=COMMITTED_DIGEST, builder=COMMITTED_DIGEST)
            + "FROM base AS build\nRUN recipe-body\n"
        )
        args = Path("deploy/konflux/bases/oce-runtime.args")
        args.write_text(
            ARGS.format(runtime=SEED_DIGEST, builder=SEED_DIGEST).replace(
                "registry.access.redhat.com/hi/nodejs:24@",
                "registry.example.com/other/node:25@",
                1,
            )
        )
        output = assemble.render(self.image, committed)
        self.assertIn("registry.example.com/other/node:25@", output)
        self.assertIn(SEED_DIGEST, output)

    def test_only_hi_digest_lines_round_trip(self):
        committed = "ARG OCC_BUILD_REVISION=stale\n" + ARGS.format(
            runtime=COMMITTED_DIGEST, builder=COMMITTED_DIGEST
        )
        output = assemble.render(self.image, committed)
        # The non-digest lines in the committed output do not leak into the seeds.
        self.assertIn("ARG OCC_BUILD_REVISION=${OCE_COMMIT}\n", output)
        self.assertIn(COMMITTED_DIGEST, output)


class CheckTests(AssemblyFixture):
    def test_check_passes_on_a_matching_output(self):
        code = assemble.main([self.image])
        self.assertEqual(code, 0)
        self.assertEqual(assemble.main(["--check", self.image]), 0)

    def test_an_unknown_image_name_is_rejected(self):
        with self.assertRaises(SystemExit) as raised:
            assemble.main(["--check", "not-an-image"])
        # argparse rejects the unknown name after parsing: the images argument
        # cannot use choices, because with nargs="*" that also rejects the
        # empty list on Python 3.11 and older, where the default applies.
        self.assertEqual(raised.exception.code, 2)

    def test_check_fails_with_a_diff_on_a_stale_output(self):
        code = assemble.main([self.image])
        self.assertEqual(code, 0)
        self.output_path.write_text(self.output_path.read_text() + "# stale\n")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = assemble.main(["--check", self.image])
        self.assertEqual(code, 1)
        printed = buffer.getvalue()
        self.assertIn("-# stale", printed)
        self.assertIn("is stale", printed)

    def test_check_fails_when_the_output_is_missing(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = assemble.main(["--check", self.image])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
