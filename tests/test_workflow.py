#!/usr/bin/env python3
"""Tests for the workflow: input compatibility, job graph, and the CI fixes. Run: python3 -m unittest discover -s tests -v"""

import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "build.yml"

spec = importlib.util.spec_from_file_location("graph", ROOT / ".github" / "scripts" / "validate_workflow_graph.py")
graph = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graph)

# Every input of the workflow form as it was before the source registry. `gh workflow run -f KEY=value` keeps
# working only while all of these exist with the same type and default (options may be added, never removed).
ORIGINAL_INPUTS = json.loads(r"""{"TODO": {"type": "choice", "default": "kernel", "options": ["kernel", "defconfig"]}, "TEST": {"type": "choice", "default": "no", "options": ["no", "yes"]}, "LTO": {"type": "choice", "default": "thinLTO", "options": ["noneLTO", "thinLTO", "fullLTO"]}, "KERNEL_VERSION": {"type": "choice", "default": "6.1", "options": ["All", "5.10", "5.15", "6.1", "6.6", "6.12"]}, "KERNEL_EXACT_VERSION": {"type": "string", "default": ""}, "BUILD_VANILLA": {"type": "boolean", "default": true}, "BUILD_KSU": {"type": "boolean", "default": true}, "BUILD_KSU_SUSFS": {"type": "boolean", "default": true}, "CLEAN_LTO_CACHE": {"type": "boolean", "default": true}, "DROIDSPACES": {"type": "boolean", "default": true}, "NH": {"type": "boolean", "default": true}, "NM": {"type": "boolean", "default": false}, "BUILD_KSUN_SUSFS": {"type": "boolean", "default": false}, "BUILD_FINA_SUSFS": {"type": "boolean", "default": false}, "BUILD_SKSU_SUSFS": {"type": "boolean", "default": false}, "BUILD_KOWSU": {"type": "boolean", "default": false}, "BUILD_RKSU_SUSFS": {"type": "boolean", "default": false}, "BUILD_MAMBO_SUSFS": {"type": "boolean", "default": false}, "MM": {"type": "boolean", "default": true}, "ZSTD": {"type": "boolean", "default": false}, "LZ4KD": {"type": "boolean", "default": false}, "REKERNEL": {"type": "boolean", "default": false}}""")


def load():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def form(data):
    return data[True]["workflow_dispatch"]["inputs"]


class InputCompatibility(unittest.TestCase):
    def test_every_original_input_still_exists_with_the_same_type_and_default(self):
        current = form(load())
        for key, old in ORIGINAL_INPUTS.items():
            if key in ("BUILD_RKSU_SUSFS", "BUILD_MAMBO_SUSFS"):
                continue  # now repository variables; the form is at GitHub's limit
            self.assertIn(key, current, f"input {key} was removed")
            self.assertEqual(current[key].get("type", "string"), old["type"], key)
            self.assertEqual(current[key].get("default"), old["default"], key)
            for option in old.get("options", []):
                self.assertIn(option, current[key]["options"], f"{key}: option {option!r} was removed")

    def test_only_the_documented_inputs_were_added(self):
        added = set(form(load())) - set(ORIGINAL_INPUTS)
        self.assertEqual(added, {"KERNEL_SOURCE", "ALLOW_UNVERIFIED", "TOOLCHAIN", "BUILD_BSU_SUSFS", "BUILD_MIDORI_SUSFS"})

    def test_new_inputs_default_to_todays_behavior(self):
        current = form(load())
        self.assertEqual(current["KERNEL_SOURCE"]["default"], "")
        self.assertIs(current["ALLOW_UNVERIFIED"]["default"], False)

    def test_no_label_or_option_uses_an_emoji(self):
        import re
        emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")
        for key, spec in form(load()).items():
            self.assertIsNone(emoji.search(spec.get("description", "")), key)
            for option in spec.get("options", []):
                self.assertIsNone(emoji.search(str(option)), key)

    def test_the_toolchain_input_defaults_to_todays_compiler(self):
        spec = form(load())["TOOLCHAIN"]
        self.assertEqual((spec["type"], spec["default"]), ("choice", "neutron"))
        self.assertEqual(spec["options"], ["neutron", "aosp", "cirrus", "weebx", "zyc", "kleaf"])

    def test_every_toolchain_option_exists_in_the_registry_and_the_other_way_round(self):
        import json
        reg = json.loads((ROOT / "data" / "toolchains.json").read_text())
        self.assertEqual(sorted(form(load())["TOOLCHAIN"]["options"]), sorted(reg["toolchains"]))
        self.assertEqual(reg["default"], form(load())["TOOLCHAIN"]["default"])

    def test_the_form_has_no_input_that_asks_for_a_variable_the_repository_is_missing(self):
        text = (ROOT / ".github/workflows/build.yml").read_text()
        for gone in ("RKSU_REPO is unset", "MAMBOSU_REPO is unset", "needs RKSU_REPO", "needs MAMBOSU_REPO"):
            self.assertNotIn(gone, text)

    def test_form_stays_within_githubs_limit(self):
        self.assertLessEqual(len(form(load())), 25)

    def test_labels_are_short_and_grouped(self):
        for key, spec in form(load()).items():
            self.assertLessEqual(len(spec["description"]), 55, key)
            self.assertRegex(spec["description"], r"^(Run|Kernel|Root|Feature) · ", key)


class GraphValidator(unittest.TestCase):
    def problems(self, mutate=None, root=ROOT):
        data = load()
        if mutate:
            mutate(data)
        return graph.check_workflow(data, "build.yml", root)

    def assertFlagged(self, mutate, fragment):
        found = self.problems(mutate)
        self.assertTrue(any(fragment in p for p in found), f"expected {fragment!r} in {found}")

    def test_the_real_workflows_pass(self):
        self.assertEqual(self.problems(), [])

    def test_need_on_a_missing_job(self):
        self.assertFlagged(lambda d: d["jobs"]["build"].update(needs=["prepare", "ghost"]), "needs 'ghost', which does not exist")

    def test_circular_needs(self):
        self.assertFlagged(lambda d: d["jobs"]["prepare"].update(needs=["build"]), "in a circle")

    def test_output_that_does_not_exist(self):
        def mutate(d):
            d["jobs"]["build"]["strategy"]["matrix"] = "${{ fromJson(needs.prepare.outputs.nothing) }}"
        self.assertFlagged(mutate, "declares no output 'nothing'")

    def test_using_a_job_that_is_not_in_needs(self):
        def mutate(d):
            d["jobs"]["build"]["needs"] = ["prepare"]
            d["jobs"]["build"]["if"] = "${{ needs.ensure-cache-release.result == 'success' }}"
        self.assertFlagged(mutate, "without listing 'ensure-cache-release' in its needs")

    def test_step_id_that_does_not_exist(self):
        def mutate(d):
            d["jobs"]["prepare"]["steps"][-1]["env"]["X"] = "${{ steps.nope.outputs.lines }}"
        self.assertFlagged(mutate, "steps.nope")

    def test_undefined_input(self):
        def mutate(d):
            d["jobs"]["prepare"]["steps"][-1]["env"]["X"] = "${{ github.event.inputs.NOT_AN_INPUT }}"
        self.assertFlagged(mutate, "input 'NOT_AN_INPUT'")

    def test_more_than_25_inputs(self):
        def mutate(d):
            form(d)["EXTRA_0"] = {"type": "string", "default": ""}
        self.assertFlagged(mutate, "has 26 inputs, GitHub allows 25")

    def test_invalid_defaults(self):
        self.assertFlagged(lambda d: form(d)["LTO"].update(default="superLTO"), "not one of its options")
        self.assertFlagged(lambda d: form(d)["NH"].update(default="yes"), "boolean but its default")

    def test_missing_local_action(self):
        def mutate(d):
            d["jobs"]["build"]["steps"].append({"uses": "./.github/actions/not-there"})
        self.assertFlagged(mutate, "local action ./.github/actions/not-there")


class CiFixes(unittest.TestCase):
    """The reliability fixes from the first round, pinned so they cannot silently regress."""

    def test_builds_wait_for_the_cache_release_but_do_not_depend_on_its_success(self):
        build = load()["jobs"]["build"]
        self.assertEqual(sorted(build["needs"]), ["ensure-cache-release", "prepare"])
        self.assertIn("!cancelled()", build["if"])
        self.assertIn("needs.prepare.result == 'success'", build["if"])

    def test_one_failed_variant_does_not_cancel_the_others(self):
        self.assertIs(load()["jobs"]["build"]["strategy"]["fail-fast"], False)

    def test_release_and_upload_are_skipped_when_no_build_ran(self):
        jobs = load()["jobs"]
        self.assertIn("needs.build.result != 'skipped'", jobs["upload-all"]["if"])
        # a release needs every build job to have succeeded
        self.assertIn("needs.build.result == 'success'", jobs["release"]["if"])

    def test_release_is_only_created_when_a_zip_exists(self):
        steps = load()["jobs"]["release"]["steps"]
        upload = next(s for s in steps if s.get("name", "").startswith("Upload All Builds to release repo"))
        self.assertEqual(upload["if"], "steps.sums.outputs.has_zips == 'true'")

    def test_matrix_is_limited_to_the_lines_the_gate_allowed(self):
        steps = load()["jobs"]["prepare"]["steps"]
        matrix = next(s for s in steps if s.get("id") == "set-matrix")
        self.assertEqual(matrix["env"]["ALLOWED_LINES"], "${{ steps.gate.outputs.lines }}")

    def test_kernel_source_variables_are_defined_once_at_workflow_level(self):
        data = load()
        for key in ("KERNEL_REPO", "KERNEL_BRANCH", "KERNEL_BRANCH_NH", "KERNEL_REPO_6_1", "KERNEL_BRANCH_6_12"):
            self.assertIn(key, data["env"], key)
        build_step = next(s for s in data["jobs"]["build"]["steps"] if s.get("name") == "Run Build Script")
        for key in ("KERNEL_REPO", "KERNEL_BRANCH", "KERNEL_REPO_6_1"):
            self.assertNotIn(key, build_step["env"], f"{key} would shadow the workflow-level value")
        for key in ("KERNEL_SOURCE", "KERNEL_EXACT_VERSION", "ALLOW_UNVERIFIED", "HYPERCORE_DEVICE"):
            self.assertIn(key, build_step["env"], key)


class PinHandOff(unittest.TestCase):
    """The first job resolves the version pin once; every build uses that result and never the raw input."""

    def test_prepare_publishes_the_resolved_pin(self):
        data = load()
        outputs = data["jobs"]["prepare"]["outputs"]
        for name in ("pin_request", "pin_version", "pin_commit"):
            self.assertEqual(outputs[name], "${{ steps.gate.outputs.%s }}" % name)
        gate = next(s for s in data["jobs"]["prepare"]["steps"] if s.get("id") == "gate")
        for name in ("pin_request", "pin_version", "pin_commit"):
            self.assertIn(f'echo "{name}=$' , gate["run"], name)
        self.assertIn("preflight_pin", gate["run"])
        self.assertIn("py/sources.py version-check", gate["run"])

    def test_builds_take_the_pin_from_the_first_job_not_from_the_input(self):
        build_step = next(s for s in load()["jobs"]["build"]["steps"] if s.get("name") == "Run Build Script")
        self.assertEqual(build_step["env"]["KERNEL_EXACT_VERSION"], "${{ needs.prepare.outputs.pin_version }}")
        self.assertEqual(build_step["env"]["KERNEL_PIN_REQUEST"], "${{ needs.prepare.outputs.pin_request }}")
        self.assertEqual(build_step["env"]["KERNEL_PIN_COMMIT"], "${{ needs.prepare.outputs.pin_commit }}")
        self.assertNotIn("github.event.inputs.KERNEL_EXACT_VERSION", json.dumps(build_step["env"]))

    def test_the_first_job_resolves_the_raw_input_exactly_once(self):
        data = load()
        raw = [name for name, job in data["jobs"].items()
               if "github.event.inputs.KERNEL_EXACT_VERSION" in json.dumps(job)]
        self.assertEqual(raw, ["prepare"])


class VersionFieldLabel(unittest.TestCase):
    """The label of KERNEL_EXACT_VERSION has to name everything the field accepts."""

    @staticmethod
    def selectors():
        sys.path.insert(0, str(ROOT / "py"))
        import kernel_versions
        return kernel_versions.KEYWORDS

    def label(self):
        return form(load())["KERNEL_EXACT_VERSION"]["description"]

    def test_it_names_both_latest_selectors(self):
        label = self.label()
        self.assertIn("latest-lts", label)
        self.assertIn("latest-stable", label)

    def test_it_names_every_selector_the_resolver_supports(self):
        """If a selector is ever added to kernel_versions.py, the form label has to be updated with it."""
        for keyword in self.selectors():
            self.assertIn(keyword, self.label(), f"the form label does not mention {keyword}")

    def test_it_still_says_a_version_or_a_commit_can_be_given(self):
        label = self.label().lower()
        self.assertIn("version", label)
        self.assertIn("commit", label)

    def test_the_label_is_exactly_the_reviewed_text_and_fits_the_limit(self):
        self.assertEqual(self.label(), "Kernel · Version, commit, latest-lts or latest-stable")
        self.assertLessEqual(len(self.label()), 55)

    def test_the_readme_describes_the_same_two_selectors(self):
        row = next(line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if line.startswith("| Kernel | `KERNEL_EXACT_VERSION`"))
        for keyword in self.selectors():
            self.assertIn(keyword, row)

    def test_the_key_type_and_default_are_unchanged(self):
        spec = form(load())["KERNEL_EXACT_VERSION"]
        self.assertEqual((spec.get("type"), spec.get("default")), ("string", ""))


if __name__ == "__main__":
    unittest.main()
