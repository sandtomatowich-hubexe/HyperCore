#!/usr/bin/env python3
"""Tests for the Telegram notification: a source HyperCore manages and the upstream project it comes from must never
be presented as the same thing. The managed fork in these tests is a FIXTURE; no such repository exists yet."""

import importlib.util
import json
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("CHAT_ID", "1")

spec = importlib.util.spec_from_file_location("telegram_release", ROOT / ".github" / "scripts" / "telegram_release.py")
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)

UPSTREAM = "https://github.com/ahmed-alnassif/GKI-Duchamp-6.1"
SHA = "a" * 40


def _content(cell):
    """A cell holds plain text or a button chip."""
    inner = cell["text"]
    return inner["button"] if isinstance(inner, dict) else {"text": inner}


def rows(meta):
    """The first table as {label: text-or-chip-label}."""
    table = tg.build_blocks(meta, "x.zip", "kernelzip")[0]["cells"]
    return {left["text"]: _content(right)["text"] for left, right in table}


def urls(meta):
    table = tg.build_blocks(meta, "x.zip", "kernelzip")[0]["cells"]
    return {left["text"]: _content(right).get("url") for left, right in table}


EXTERNAL = {"variant": "KSU", "linux": "6.1.177", "source_repo": "ahmed-alnassif/GKI-Duchamp-6.1", "source_branch": "GKID-6.1",
            "commit": SHA, "provenance": {"role": "external", "kind": "device", "upstream_repo": UPSTREAM, "upstream_branch": "GKID-6.1"}}
MANAGED = {"variant": "KSU", "linux": "6.1.177", "source_repo": "example-org/fork-of-duchamp-6.1", "source_branch": "hypercore/6.1",
           "commit": SHA, "provenance": {"role": "managed", "kind": "device", "upstream_repo": UPSTREAM, "upstream_branch": "GKID-6.1"}}


class Blocks(unittest.TestCase):
    def test_an_external_source_is_labelled_as_the_upstream_project(self):
        table = rows(EXTERNAL)
        self.assertIn("Source (upstream)", table)
        self.assertNotIn("Upstream", table)

    def test_a_managed_source_is_labelled_as_hypercore_and_names_its_upstream(self):
        table = rows(MANAGED)
        self.assertEqual(table["Source (HyperCore-managed)"], "fork-of-duchamp-6.1")
        self.assertEqual(table["Branch"], "hypercore/6.1")
        self.assertEqual(table["Upstream"], "GKI-Duchamp-6.1")
        self.assertEqual(table["Upstream branch"], "GKID-6.1")
        link = urls(MANAGED)
        self.assertEqual(link["Source (HyperCore-managed)"], "https://github.com/example-org/fork-of-duchamp-6.1")
        self.assertEqual(link["Upstream"], UPSTREAM)
        self.assertEqual(link["Upstream branch"], f"{UPSTREAM}/tree/GKID-6.1")

    def test_the_commit_is_shown_short_and_links_to_the_full_one(self):
        self.assertEqual(rows(MANAGED)["Commit"], SHA[:12])
        self.assertEqual(urls(MANAGED)["Commit"], f"https://github.com/example-org/fork-of-duchamp-6.1/commit/{SHA}")

    def test_commit_links_for_googlesource_use_its_own_form(self):
        meta = dict(EXTERNAL, source_repo="https://android.googlesource.com/kernel/common", source_branch="android15-6.6-lts")
        self.assertEqual(urls(meta)["Commit"], f"https://android.googlesource.com/kernel/common/+/{SHA}")

    def test_a_source_replaced_by_a_variable_is_labelled_custom_and_hides_the_upstream_claim(self):
        meta = dict(MANAGED, source_overridden=True)
        table = rows(meta)
        self.assertIn("Source (custom)", table)
        self.assertNotIn("Upstream", table)

    def test_old_metadata_without_provenance_looks_exactly_as_before(self):
        meta = {"variant": "KSU", "linux": "6.1.177", "source_repo": "owner/repo", "source_branch": "main"}
        table = rows(meta)
        self.assertEqual(list(table)[:3], ["Kernel", "Source", "Branch"])
        self.assertNotIn("Commit", table)
        self.assertNotIn("Upstream", table)

    def test_fallback_caption_tells_the_two_apart_too(self):
        managed = tg.fallback_caption(MANAGED)
        self.assertIn("Source (HyperCore-managed): example-org/fork-of-duchamp-6.1 @ hypercore/6.1", managed)
        self.assertIn(f"Upstream: {UPSTREAM} @ GKID-6.1", managed)
        external = tg.fallback_caption(EXTERNAL)
        self.assertIn("Source (upstream): ahmed-alnassif/GKI-Duchamp-6.1 @ GKID-6.1", external)
        self.assertNotIn("Upstream:", external)
        self.assertLessEqual(len(managed), 1000)


def features(meta):
    """The feature table (second block) as {label: button dict}."""
    table = tg.build_blocks(meta, "x.zip", "kernelzip")[1]["cells"]
    return {left["text"]: _content(right) for left, right in table}


FULL = dict(EXTERNAL, lto="noneLTO",
            features={"droidspaces": True, "rekernel": True, "nomount": True, "zstd": True, "lz4kd": True},
            feature_versions={"nomount": "v2.3.1", "rekernel": "11.7"},
            root={"name": "KernelSU-Next", "repo": "KernelSU-Next/KernelSU-Next", "version": "v3.4.2", "count": "3660"})


class Colours(unittest.TestCase):
    """Chips without a style are drawn flat grey; the status chips must carry the Bot API colours."""

    def test_enabled_features_are_green_and_disabled_ones_red(self):
        f = features(dict(FULL, features={"droidspaces": False, "rekernel": True}))
        self.assertEqual(f["Re:Kernel"]["style"], "success")
        self.assertEqual(f["Droidspaces"]["style"], "danger")
        self.assertEqual(f["Droidspaces"]["text"], "Disable")

    def test_lto_is_red_when_off_and_green_when_on(self):
        self.assertEqual(rows(FULL)["LTO"], "NoLTO")
        t1 = tg.build_blocks(FULL, "x.zip", "kernelzip")[0]["cells"]
        self.assertEqual(_content(t1[-1][1])["style"], "danger")
        on = tg.build_blocks(dict(FULL, lto="thinLTO"), "x.zip", "kernelzip")[0]["cells"]
        self.assertEqual(_content(on[-1][1])["style"], "success")

    def test_features_link_to_their_project_and_show_the_version(self):
        f = features(FULL)
        self.assertEqual(f["Mountless Engine"]["text"], "NoMount v2.3.1")
        self.assertEqual(f["Mountless Engine"]["url"], "https://github.com/maxsteeel/nomount")
        self.assertEqual(f["Re:Kernel"]["text"], "11.7")
        self.assertEqual(f["Re:Kernel"]["url"], "https://github.com/Sakion-Team/Re-Kernel")
        self.assertEqual(f["Droidspaces"]["url"], "https://github.com/ravindu644/Droidspaces-OSS")

    def test_a_feature_without_a_known_version_still_says_enable(self):
        f = features(dict(FULL, feature_versions={}))
        self.assertEqual(f["Re:Kernel"]["text"], "Enable")

    def test_old_metadata_without_feature_versions_still_renders(self):
        f = features({"variant": "KSU", "linux": "6.1.1", "features": {}})
        self.assertEqual(f["Droidspaces"]["text"], "Disable")
        # Metadata from before states were recorded has no evidence for these, so none is shown as enabled
        for name in ("NTSync", "Baseband Guard", "MGLRU", "BBRv3"):
            self.assertEqual(f[name]["text"], "Unknown", name)
            self.assertNotIn("style", f[name], name)

    def test_the_root_button_is_blue(self):
        blocks = tg.build_blocks(FULL, "x.zip", "kernelzip")
        root = [b for b in blocks if b["type"] == "buttons"][0]["buttons"][0]
        self.assertEqual(root["style"], "primary")
        self.assertIn("KernelSU-Next v3.4.2 (3660)", root["text"])

    def test_skipped_optional_patches_are_shown_not_hidden(self):
        meta = dict(FULL, skipped_optional=["bbrv3.patch", "bbrv3.patch"], feature_status={"bbrv3": "skipped"})
        f = features(meta)
        self.assertEqual(f["BBRv3"]["text"], "Skipped")
        self.assertEqual(f["Skipped patches"]["text"], "1 optional")  # the duplicate entry counts once
        self.assertEqual(f["Skipped patches"]["style"], "danger")
        self.assertIn("bbrv3.patch", tg.fallback_caption(meta))
        self.assertEqual(tg.fallback_caption(meta).count("bbrv3.patch"), 1)
        self.assertNotIn("Skipped patches", features(FULL))


class Delivery:
    """Runs main() against a scripted Bot API: replies is a list of (ok, description) in call order."""

    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def run(self):
        def fake_call(method, fields, upload=None):
            self.sent.append((method, '"style"' in fields.get("rich_message", "")))
            return self.replies.pop(0) if self.replies else (True, "")
        import tempfile
        d = tempfile.mkdtemp()
        Path(d, "a.zip").write_bytes(b"x")
        old = (tg.call, tg.ART)
        tg.call, tg.ART = fake_call, d
        try:
            return tg.main()
        finally:
            tg.call, tg.ART = old


class StyleRetry(unittest.TestCase):
    def test_telegram_rejecting_the_style_field_retries_once_without_colour(self):
        d = Delivery([(False, "Bad Request: unsupported field 'style' in button"), (True, "")])
        self.assertEqual(d.run(), 0)
        self.assertEqual(d.sent, [("sendRichMessage", True), ("sendRichMessage", False)])

    def test_an_unrelated_api_error_is_not_retried_as_a_style_problem(self):
        for desc in ("Bad Request: chat not found", "Bad Request: message is too long", "Forbidden: bot was blocked by the user"):
            d = Delivery([(False, desc), (True, "")])
            d.run()
            self.assertEqual([m for m, _ in d.sent].count("sendRichMessage"), 1, desc)

    def test_network_errors_and_timeouts_are_never_retried(self):
        # "no JSON reply" is what call() reports when curl failed or timed out: the message may have been delivered
        for desc in ("no JSON reply (curl: (28) Operation timed out)", "no JSON reply (curl: (56) Recv failure)"):
            d = Delivery([(False, desc), (True, "")])
            d.run()
            self.assertEqual([m for m, _ in d.sent].count("sendRichMessage"), 1, desc)

    def test_rate_limits_and_server_errors_are_never_retried(self):
        for desc in ("Too Many Requests: retry after 5", "Internal Server Error", "Bad Gateway"):
            d = Delivery([(False, desc), (True, "")])
            d.run()
            self.assertEqual([m for m, _ in d.sent].count("sendRichMessage"), 1, desc)

    def test_the_plain_document_fallback_is_unchanged(self):
        d = Delivery([(False, "Bad Request: chat not found"), (True, "")])
        self.assertEqual(d.run(), 0)
        self.assertEqual(d.sent, [("sendRichMessage", True), ("sendDocument", False)])

    def test_a_rejected_retry_still_ends_in_the_plain_fallback(self):
        d = Delivery([(False, "Bad Request: unknown field style"), (False, "Bad Request: unknown rich message"), (True, "")])
        self.assertEqual(d.run(), 0)
        self.assertEqual([m for m, _ in d.sent], ["sendRichMessage", "sendRichMessage", "sendDocument"])

    def test_the_decision_function(self):
        yes = tg.is_style_rejection
        self.assertTrue(yes("Bad Request: can't parse button: unsupported field style"))
        self.assertFalse(yes("no JSON reply (timeout about style)"))
        self.assertFalse(yes("Too Many Requests: retry after 3 (style)"))
        self.assertFalse(yes("Bad Request: lifestyle"))
        self.assertFalse(yes(""))
        self.assertFalse(yes(None))


class StripStyles(unittest.TestCase):
    def test_only_button_styles_are_removed(self):
        blocks = [
            {"type": "text", "style": "keep-me", "entities": [{"type": "x", "style": "keep-me-too"}]},
            {"type": "table", "cells": [[{"text": "a", "style": "cell-style"},
                                         {"type": "button", "button": {"text": "b", "url": "u", "style": "success"}}]]},
            {"type": "buttons", "buttons": [{"text": "c", "url": "u", "style": "primary"}], "style": "row-style"},
        ]
        out = tg.strip_styles(blocks)
        self.assertEqual(out[0], blocks[0])
        self.assertEqual(out[1]["cells"][0][0], {"text": "a", "style": "cell-style"})
        self.assertEqual(out[1]["cells"][0][1]["button"], {"text": "b", "url": "u"})
        self.assertEqual(out[2]["buttons"], [{"text": "c", "url": "u"}])
        self.assertEqual(out[2]["style"], "row-style")
        self.assertIn("success", json.dumps(blocks))  # the input is not modified

    def test_a_real_message_loses_exactly_its_button_colours(self):
        blocks = tg.build_blocks(FULL, "x.zip", "kernelzip")
        plain = json.dumps(tg.strip_styles(blocks))
        self.assertNotIn('"style"', plain)
        coloured = json.dumps(blocks)
        for colour in ("success", "danger", "primary"):
            coloured = coloured.replace(f', "style": "{colour}"', "")
        self.assertEqual(plain, coloured)


class FeatureStates(unittest.TestCase):
    """NTSync, Baseband Guard, BBRv3 and MGLRU show what the build recorded, never an assumption."""

    def status(self, **states):
        return features(dict(FULL, feature_status=states))

    def test_applied_is_green(self):
        f = self.status(ntsync="applied", baseband_guard="applied", bbrv3="applied", mglru="applied")
        for name in ("NTSync", "Baseband Guard", "MGLRU", "BBRv3"):
            self.assertEqual(f[name]["style"], "success", name)

    def test_skipped_is_red_and_says_so(self):
        f = self.status(ntsync="skipped", baseband_guard="skipped", bbrv3="skipped", mglru="skipped")
        for name in ("NTSync", "Baseband Guard", "MGLRU", "BBRv3"):
            self.assertEqual((f[name]["text"], f[name]["style"]), ("Skipped", "danger"), name)

    def test_not_attempted_is_plain(self):
        f = self.status(ntsync="not_attempted")
        self.assertEqual(f["NTSync"]["text"], "Not attempted")
        self.assertNotIn("style", f["NTSync"])

    def test_each_feature_follows_its_own_state(self):
        f = self.status(ntsync="applied", baseband_guard="skipped", bbrv3="not_attempted", mglru="applied")
        self.assertEqual([f[n]["text"] for n in ("NTSync", "Baseband Guard", "BBRv3", "MGLRU")],
                         ["Enable", "Skipped", "Not attempted", "Enable"])

    def test_bbrv3_is_not_enabled_just_because_nothing_was_skipped(self):
        for meta in (dict(FULL), dict(FULL, skipped_optional=[]), dict(FULL, feature_status={})):
            self.assertEqual(features(meta)["BBRv3"]["text"], "Unknown")
        self.assertEqual(features(dict(FULL, skipped_optional=["bbrv3.patch"]))["BBRv3"]["text"], "Skipped")

    def test_applied_bbrv3_shows_where_it_came_from(self):
        f = features(dict(FULL, feature_status={"bbrv3": "applied"}, feature_versions={"bbrv3": "Google"},
                          feature_repos={"bbrv3": "google/bbr"}))
        self.assertEqual((f["BBRv3"]["text"], f["BBRv3"]["url"]), ("Google", "https://github.com/google/bbr"))

    def test_an_unknown_state_value_is_not_trusted(self):
        self.assertEqual(self.status(ntsync="enabled")["NTSync"]["text"], "Unknown")

    def test_the_plain_fallback_names_the_features_that_were_not_integrated(self):
        meta = dict(FULL, feature_status={"ntsync": "skipped", "baseband_guard": "applied", "bbrv3": "skipped", "mglru": "applied"})
        cap = tg.fallback_caption(meta)
        self.assertIn("Not integrated: NTSync, BBRv3", cap)
        self.assertNotIn("Baseband Guard", cap)
        self.assertNotIn("Not integrated", tg.fallback_caption(FULL))


class LegacyMetadata(unittest.TestCase):
    def test_metadata_written_by_the_original_build_still_renders_everywhere(self):
        old = {"zip": "A-B-v1.zip", "variant": "KSU", "linux": "6.1.100", "compiler": "clang 17", "lto": "thinLTO",
               "features": {"droidspaces": True, "zstd": True}, "root": {"name": "KernelSU", "repo": "tiann/KernelSU", "version": "v1", "count": "9"}}
        blocks = tg.build_blocks(old, "A-B-v1.zip", "kernelzip")
        json.dumps(blocks)
        self.assertEqual(features(old)["Droidspaces"]["text"], "Enable")
        self.assertIn("Linux 6.1.100", tg.fallback_caption(old))


if __name__ == "__main__":
    unittest.main()
