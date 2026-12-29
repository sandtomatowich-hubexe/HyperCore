#!/usr/bin/env python3
"""HC-REQ-BUILD-TIMESTAMP-001: the policy is validated and resolved before the kernel is built, the effective value reaches
Kbuild, the record preserves its provenance, and the result is compared with what the built kernel reports."""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bt", ROOT / "py" / "build_timestamp.py")
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)

GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
EPOCH = 1795656819  # 2026-11-26T01:33:39Z, the example of the requirement
EXPECT = "Thu Nov 26 01:33:39 UTC 2026"


def cfg(**over):
    c = {"schema": 1, "policy": "source-derived", "reproducible": {"timestamp": "2026-11-26T01:33:39Z"},
         "build_time": {"source": "runner-clock"}, "source_derived": {"source": "kernel-source-head"},
         "output": {"timezone": "UTC", "format": "kbuild-date"}}
    c.update(over)
    return c


def make_repo(date="2026-11-26T01:33:39Z"):
    d = tempfile.mkdtemp(prefix="hc-ts-")
    env = dict(GIT_ENV, GIT_COMMITTER_DATE=date, GIT_AUTHOR_DATE=date)
    subprocess.run("git init -q . && echo a > f && git add f && git commit -qm c", shell=True, cwd=d, env=env, check=True)
    return d


class Format(unittest.TestCase):
    def test_the_example_of_the_requirement(self):
        self.assertEqual(bt.kbuild_date(EPOCH), EXPECT)

    def test_the_day_is_padded_with_a_space_like_date_does(self):
        self.assertEqual(bt.kbuild_date(1796371200 + 0), bt.kbuild_date(1796371200))
        self.assertEqual(bt.kbuild_date(1764806400), "Thu Dec  4 00:00:00 UTC 2025")

    def test_it_matches_the_date_command_in_utc(self):
        for epoch in (0, EPOCH, 1764806400, 1809820800):
            out = subprocess.run(["date", "-u", "-d", f"@{epoch}", "+%a %b %e %H:%M:%S UTC %Y"], capture_output=True, text=True,
                                 env=dict(os.environ, LC_ALL="C")).stdout.strip()
            self.assertEqual(bt.kbuild_date(epoch), out)


class Validation(unittest.TestCase):
    def ok(self, c=None, env=None):
        return bt.configured(c or cfg(), env or {})

    def bad(self, c=None, env=None):
        with self.assertRaises(bt.PolicyError) as cm:
            bt.configured(c or cfg(), env or {})
        return str(cm.exception)

    def test_the_shipped_configuration_is_valid(self):
        c = bt.configured(bt.load_config(ROOT / "data" / "build-timestamp.json"), {})
        self.assertEqual(c["policy"], "build-time")

    def test_each_supported_policy_is_accepted(self):
        for p in bt.POLICIES:
            self.assertEqual(self.ok(cfg(policy=p))["policy"], p)

    def test_unknown_policy_schema_zone_and_format_are_refused(self):
        self.assertIn("unknown timestamp policy", self.bad(cfg(policy="now")))
        self.assertIn("schema must be 1", self.bad(cfg(schema=2)))
        self.assertIn("output.timezone", self.bad(cfg(output={"timezone": "Asia/Tehran", "format": "kbuild-date"})))
        self.assertIn("output.format", self.bad(cfg(output={"timezone": "UTC", "format": "%c"})))

    def test_reproducible_needs_a_real_utc_time(self):
        for value in ("", None, "2026-11-26 01:33:39", "2026-11-26T01:33:39+03:30", "2026-13-40T25:61:61Z", "yesterday", 5):
            self.assertIn("reproducible timestamp", self.bad(cfg(policy="reproducible", reproducible={"timestamp": value})), repr(value))

    def test_unsupported_sources_are_refused(self):
        self.assertIn("runner-clock", self.bad(cfg(policy="build-time", build_time={"source": "ntp"})))
        self.assertIn("kernel-source-head", self.bad(cfg(policy="source-derived", source_derived={"source": "tag"})))

    def test_the_variable_overrides_the_file_and_says_so(self):
        c = self.ok(cfg(policy="source-derived"), {"HYPERCORE_TIMESTAMP_POLICY": "build-time"})
        self.assertEqual((c["policy"], c["policy_from"]), ("build-time", "variable HYPERCORE_TIMESTAMP_POLICY"))
        self.assertEqual(self.ok()["policy_from"], "build-timestamp.json")

    def test_an_invalid_variable_is_an_error_not_a_silent_fallback(self):
        self.assertIn("unknown timestamp policy", self.bad(env={"HYPERCORE_TIMESTAMP_POLICY": "latest"}))

    def test_a_blank_variable_means_not_set(self):
        self.assertEqual(self.ok(env={"HYPERCORE_TIMESTAMP_POLICY": "  ", "HYPERCORE_TIMESTAMP": ""})["policy_from"], "build-timestamp.json")

    def test_the_fixed_time_variable_needs_the_reproducible_policy_and_a_valid_time(self):
        self.assertIn("only used by the reproducible policy", self.bad(env={"HYPERCORE_TIMESTAMP": "2026-01-01T00:00:00Z"}))
        self.assertIn("reproducible timestamp", self.bad(env={"HYPERCORE_TIMESTAMP_POLICY": "reproducible", "HYPERCORE_TIMESTAMP": "soon"}))
        c = self.ok(env={"HYPERCORE_TIMESTAMP_POLICY": "reproducible", "HYPERCORE_TIMESTAMP": "2026-01-01T00:00:00Z"})
        self.assertEqual(c["fixed_from"], "variable HYPERCORE_TIMESTAMP")

    def test_a_missing_or_broken_file_is_an_error(self):
        with self.assertRaises(bt.PolicyError):
            bt.load_config("/nonexistent/build-timestamp.json")
        broken = Path(tempfile.mkdtemp()) / "b.json"
        broken.write_text("{nope")
        with self.assertRaises(bt.PolicyError):
            bt.load_config(broken)


class Resolution(unittest.TestCase):
    def test_reproducible_is_the_configured_time_whatever_the_clock_says(self):
        c = cfg(policy="reproducible")
        a = bt.plan(c, {}, now=1)
        b = bt.plan(c, {}, now=2_000_000_000)
        self.assertEqual(a, b)
        self.assertEqual(a["effective_kbuild_build_timestamp"], EXPECT)
        self.assertEqual((a["selected_source"], a["resolved_utc"], a["resolved_epoch"]), ("config-fixed", "2026-11-26T01:33:39Z", EPOCH))

    def test_repeated_planning_is_stable_for_the_deterministic_policies(self):
        repo = make_repo()
        for policy in ("reproducible", "source-derived"):
            plans = [bt.plan(cfg(policy=policy), {}, repo, now=n) for n in (1, 5, 10**9)]
            self.assertEqual(plans[0], plans[1])
            self.assertEqual(plans[1], plans[2])

    def test_source_derived_uses_the_commit_time_and_records_the_revision(self):
        repo = make_repo("2026-11-26T01:33:39Z")
        p = bt.plan(cfg(policy="source-derived"), {}, repo)
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(p["source_revision"], head)
        self.assertEqual((p["resolved_epoch"], p["effective_kbuild_build_timestamp"], p["selected_source"]), (EPOCH, EXPECT, "kernel-source-head"))

    def test_source_derived_follows_the_commit_not_the_zone_of_the_machine(self):
        repo = make_repo("2026-11-26T05:03:39+03:30")  # the same instant written in another zone
        self.assertEqual(bt.plan(cfg(policy="source-derived"), {"TZ": "Asia/Tehran"}, repo)["effective_kbuild_build_timestamp"], EXPECT)

    def test_source_derived_without_a_usable_source_fails_and_never_uses_the_clock(self):
        for repo in (None, "/nonexistent", tempfile.mkdtemp()):
            with self.assertRaises(bt.PolicyError):
                bt.plan(cfg(policy="source-derived"), {}, repo, now=EPOCH)

    def test_build_time_is_the_clock_read_once_and_says_so(self):
        p = bt.plan(cfg(policy="build-time"), {}, now=EPOCH)
        self.assertEqual((p["selected_source"], p["effective_kbuild_build_timestamp"], p["source_revision"]), ("runner-clock", EXPECT, ""))

    def test_the_record_holds_everything_the_requirement_lists(self):
        p = bt.plan(cfg(policy="source-derived"), {"HYPERCORE_TIMESTAMP_POLICY": "source-derived"}, make_repo())
        for key in ("configured_policy", "policy_from", "selected_source", "resolved_utc", "resolved_epoch",
                    "effective_kbuild_build_timestamp", "format", "timezone", "source_revision", "verification"):
            self.assertIn(key, p)
        self.assertEqual(p["verification"], {"state": "not_verified"})  # configured is not the same as verified
        json.dumps(p)

    def test_an_invalid_policy_fails_planning(self):
        with self.assertRaises(bt.PolicyError):
            bt.plan(cfg(policy="nope"), {})


class Verification(unittest.TestCase):
    def record(self):
        return bt.plan(cfg(policy="reproducible"), {})

    def image(self, text):
        f = Path(tempfile.mkdtemp()) / "Image"
        f.write_bytes(b"\x00\x01junk\x00" + text.encode() + b"\x00more\x00")
        return f

    def test_the_kernel_reporting_the_effective_value_is_verified(self):
        r = self.record()
        img = self.image(f"Linux version 6.1.193-android14-11-HyperCore (Sep@MqDeadline) (clang) #1 SMP PREEMPT {EXPECT}\n")
        self.assertEqual(bt.verify(r, img), "verified")
        self.assertEqual(r["verification"]["found_in"], "kernel image")

    def test_a_different_time_in_the_kernel_is_a_mismatch(self):
        r = self.record()
        img = self.image("Linux version 6.1.193 (a@b) #1 SMP PREEMPT Fri Dec  4 08:13:18 UTC 2026\n")
        self.assertEqual(bt.verify(r, img), "mismatch")
        self.assertEqual(r["verification"]["expected"], EXPECT)
        self.assertIn("Fri Dec  4", r["verification"]["observed"])

    def test_the_generated_header_is_used_when_there_is_no_image(self):
        gen = Path(tempfile.mkdtemp())
        (gen / "utsversion.h").write_text(f'#define UTS_VERSION "#1 SMP PREEMPT {EXPECT}"\n')
        r = self.record()
        self.assertEqual(bt.verify(r, None, str(gen)), "verified")
        self.assertEqual(r["verification"]["found_in"], "include/generated/utsversion.h")

    def test_nothing_to_inspect_is_unavailable_not_verified(self):
        r = self.record()
        self.assertEqual(bt.verify(r, "/nonexistent/Image", "/nonexistent"), "unavailable")

    def test_an_image_without_a_version_line_falls_back_to_the_headers_or_is_unavailable(self):
        f = Path(tempfile.mkdtemp()) / "Image"
        f.write_bytes(b"\x00" * 64)
        self.assertEqual(bt.verify(self.record(), f), "unavailable")

    def test_the_command_exits_non_zero_only_for_a_mismatch(self):
        d = Path(tempfile.mkdtemp())
        plan = d / "plan.json"
        plan.write_text(json.dumps(self.record()))
        bad = self.image("Linux version 6.1 (a@b) #1 Fri Dec  4 08:13:18 UTC 2026\n")
        good = self.image(f"Linux version 6.1 (a@b) #1 {EXPECT}\n")
        run = lambda img: subprocess.run(["python3", str(ROOT / "py/build_timestamp.py"), "verify", "--plan", str(plan), "--image", str(img)], capture_output=True, text=True)
        self.assertEqual(run(bad).returncode, 1)
        self.assertEqual(run(good).returncode, 0)
        self.assertEqual(json.loads(plan.read_text())["verification"]["state"], "verified")


class Pipeline(unittest.TestCase):
    """The shell side, run the way build.sh runs it."""

    def setUp(self):
        self.w = Path(tempfile.mkdtemp(prefix="hc-tspipe-"))
        (self.w / "py").symlink_to(ROOT / "py")
        (self.w / "out/include/generated").mkdir(parents=True)
        (self.w / "artifacts").mkdir()
        self.repo = make_repo()
        (self.w / "summary.md").write_text("")

    def sh(self, body, **env):
        e = dict(WORKDIR=str(self.w), KSRC=self.repo, OUTDIR=str(self.w / "out"), RELEASE_DIR=str(self.w / "artifacts"),
                 GITHUB_STEP_SUMMARY=str(self.w / "summary.md"), BUILD_TIMESTAMP_CONFIG=str(self.w / "cfg.json"),
                 KSU="KSU", VARIANT="KSU", LTO="noneLTO", LINUX_VERSION="6.1.193", KERNEL_VERSION="6.1",
                 KERNEL_REPO="https://github.com/example/common", KERNEL_BRANCH="android14-6.1-lts")
        e.update(env)
        if not (self.w / "cfg.json").exists():
            (self.w / "cfg.json").write_text(json.dumps(cfg()))
        exports = "".join(f'export {k}="{v}"\n' for k, v in e.items())
        script = f'set -eo pipefail\n{exports}source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\ncd "{self.w}"\n{body}\n'
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def test_the_effective_value_is_exported_and_reaches_a_child_make(self):
        (self.w / "Makefile").write_text("all:\n\t@echo KBUILD=$(KBUILD_BUILD_TIMESTAMP)\n")
        r = self.sh('resolve_build_timestamp; make -s -C "$WORKDIR"')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"KBUILD={EXPECT}", r.stdout)

    def test_an_unresolvable_policy_stops_before_anything_else_runs(self):
        (self.w / "cfg.json").write_text(json.dumps(cfg(policy="nope")))
        r = self.sh('resolve_build_timestamp; echo "kernel would be compiled here"')
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("kernel would be compiled", r.stdout)
        self.assertFalse((self.w / "timestamp-record.json").exists())

    def test_a_missing_kernel_source_stops_the_build_instead_of_using_the_clock(self):
        r = self.sh('resolve_build_timestamp; echo "kernel would be compiled here"', KSRC="/nonexistent")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("kernel would be compiled", r.stdout)

    def test_the_policy_variable_is_honoured_by_the_pipeline(self):
        r = self.sh('resolve_build_timestamp; echo "T=$KBUILD_BUILD_TIMESTAMP"', HYPERCORE_TIMESTAMP_POLICY="reproducible",
                    HYPERCORE_TIMESTAMP="2026-01-01T00:00:00Z")
        self.assertIn("T=Thu Jan  1 00:00:00 UTC 2026", r.stdout, r.stdout + r.stderr)
        self.assertEqual(json.loads((self.w / "timestamp-record.json").read_text())["policy_from"], "variable HYPERCORE_TIMESTAMP_POLICY")

    def test_the_build_stops_when_the_kernel_reports_another_time(self):
        (self.w / "out/include/generated/utsversion.h").write_text('#define UTS_VERSION "#1 SMP PREEMPT Fri Dec  4 08:13:18 UTC 2026"\n')
        r = self.sh('resolve_build_timestamp; verify_build_timestamp; echo "zip would be made here"')
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("zip would be made", r.stdout)

    def test_a_matching_kernel_is_verified_and_summarised(self):
        (self.w / "out/include/generated/utsversion.h").write_text(f'#define UTS_VERSION "#1 SMP PREEMPT {EXPECT}"\n')
        r = self.sh('resolve_build_timestamp; verify_build_timestamp')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kernel reports it: verified", (self.w / "summary.md").read_text())
        self.assertEqual(json.loads((self.w / "timestamp-record.json").read_text())["verification"]["state"], "verified")

    def test_the_record_reaches_the_build_metadata_and_older_metadata_has_none(self):
        (self.w / "out/include/generated/utsversion.h").write_text(f'#define UTS_VERSION "#1 SMP PREEMPT {EXPECT}"\n')
        self.sh('resolve_build_timestamp; verify_build_timestamp; write_tg_meta a.zip')
        meta = json.loads((self.w / "artifacts/a.meta.json").read_text())
        bts = meta["build_timestamp"]
        self.assertEqual((bts["configured_policy"], bts["effective_kbuild_build_timestamp"], bts["verification"]["state"]),
                         ("source-derived", EXPECT, "verified"))
        self.assertEqual(len(bts["source_revision"]), 40)
        (self.w / "timestamp-record.json").unlink()
        self.sh('write_tg_meta b.zip')
        self.assertEqual(json.loads((self.w / "artifacts/b.meta.json").read_text())["build_timestamp"], {})

    def test_build_sh_resolves_before_and_verifies_after_the_compile(self):
        b = (ROOT / "build.sh").read_text()
        self.assertIn("resolve_build_timestamp", b)
        self.assertLess(b.index("resolve_build_timestamp"), b.index('make ${MAKE_ARGS[@]} CC="ccache clang"'))
        self.assertLess(b.index('make ${MAKE_ARGS[@]} CC="ccache clang"'), b.index("verify_build_timestamp"))
        self.assertNotIn("git -C $KSRC log -1 --format=%cd", b)  # the old implicit derivation is gone

    def test_the_workflow_validates_the_policy_before_any_build_job(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        self.assertIn("py/build_timestamp.py validate", wf)
        self.assertLess(wf.index("py/build_timestamp.py validate"), wf.index("jobs:\n  ensure-cache-release") + 10_000)
        self.assertEqual(wf.count("HYPERCORE_TIMESTAMP_POLICY: ${{ vars.HYPERCORE_TIMESTAMP_POLICY }}"), 2)


class ScopeBoundary(unittest.TestCase):
    def test_the_requirement_does_not_touch_release_branding_or_user_and_host(self):
        for f in ("py/build_timestamp.py", "data/build-timestamp.json"):
            text = (ROOT / f).read_text()
            for forbidden in ("LOCALVERSION", "KBUILD_BUILD_USER", "KBUILD_BUILD_HOST", "anykernel", "banner"):
                self.assertNotIn(forbidden, text.replace("Nothing here changes LOCALVERSION, KBUILD_BUILD_USER or KBUILD_BUILD_HOST.", ""), f"{f}: {forbidden}")
        build = (ROOT / "build.sh").read_text()
        self.assertIn('export KBUILD_BUILD_USER="$USER"', build)
        self.assertIn('export KBUILD_BUILD_HOST="$HOST"', build)


if __name__ == "__main__":
    unittest.main()
