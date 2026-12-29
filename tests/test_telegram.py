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

    def test_enabled_features_are_blue_when_linked_and_disabled_ones_red(self):
        f = features(dict(FULL, features={"droidspaces": False, "rekernel": True}))
        self.assertEqual(f["Re:Kernel"]["style"], "primary")  # a link to the project is highlighted blue
        self.assertEqual(f["Droidspaces"]["style"], "danger")
        self.assertEqual(f["Droidspaces"]["text"], "Disable")

    def test_lto_is_red_when_off_and_green_when_on(self):
        self.assertEqual(rows(FULL)["LTO"], "NoLTO")
        t1 = tg.build_blocks(FULL, "x.zip", "kernelzip")[0]["cells"]
        self.assertEqual(_content(t1[-1][1])["style"], "danger")
        on = tg.build_blocks(dict(FULL, lto="thinLTO"), "x.zip", "kernelzip")[0]["cells"]
        self.assertEqual(_content(on[-1][1])["style"], "success")

    def test_thinlto_and_fulllto_are_coloured_differently(self):
        # ThinLTO and FullLTO must not look alike (both used to render green)
        thin = tg.build_blocks(dict(FULL, lto="thinLTO"), "x.zip", "kernelzip")[0]["cells"]
        full = tg.build_blocks(dict(FULL, lto="fullLTO"), "x.zip", "kernelzip")[0]["cells"]
        self.assertEqual(_content(thin[-1][1])["style"], "success")
        self.assertEqual(_content(full[-1][1])["style"], "primary")
        self.assertNotEqual(_content(thin[-1][1])["style"], _content(full[-1][1])["style"])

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
        self.assertIn("KernelSU-Next Manager v3.4.2 (3660)", root["text"])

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

    def test_applied_is_highlighted(self):
        f = self.status(ntsync="applied", baseband_guard="applied", bbrv3="applied", mglru="applied")
        for name in ("NTSync", "Baseband Guard", "BBRv3"):  # these link to their project: blue
            self.assertEqual(f[name]["style"], "primary", name)
            self.assertIn("url", f[name], name)
        self.assertEqual(f["MGLRU"]["style"], "success")  # no project to link to: plain green switch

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


def make_zips(d, specs):
    """Write zips and their metadata. specs: list of (zip name, meta dict)."""
    for name, meta in specs:
        Path(d, name).write_bytes(b"x")
        Path(d, name[:-4] + ".meta.json").write_text(json.dumps(meta))


BASE = dict(FULL, lto="thinLTO", feature_status={"ntsync": "applied", "baseband_guard": "applied", "bbrv3": "skipped", "mglru": "applied"})


def root(name, repo):
    return {"name": name, "repo": repo, "version": "v1", "count": "10"}


class Grouping(unittest.TestCase):
    def specs(self):
        return [
            ("a-KSU-v1-6.1.193.zip", dict(BASE, variant="KSU", root=root("KernelSU", "tiann/KernelSU"))),
            ("b-KSUN-v1-6.1.193.zip", dict(BASE, variant="KSUN", root=root("KernelSU-Next", "KernelSU-Next/KernelSU-Next"))),
            ("c-Vanilla-v1-6.1.193.zip", dict(BASE, variant="Vanilla", root={})),
            ("d-NoLTO-v1-6.1.193.zip", dict(BASE, variant="Vanilla+NoLTO", root={}, lto="noneLTO")),
        ]

    def run_main(self, specs, replies=()):
        import tempfile
        d = tempfile.mkdtemp()
        make_zips(d, specs)
        sent = []
        replies = list(replies)

        def fake_call(method, fields, upload=None):
            sent.append((method, fields, upload))
            return replies.pop(0) if replies else (True, "")
        old = (tg.call, tg.ART, tg.time.sleep)
        tg.call, tg.ART, tg.time.sleep = fake_call, d, lambda s: None
        try:
            rc = tg.main()
        finally:
            tg.call, tg.ART, tg.time.sleep = old
        return rc, sent

    def test_kernels_with_identical_tables_share_one_message(self):
        rc, sent = self.run_main(self.specs())
        self.assertEqual(rc, 0)
        rich = [s for s in sent if s[0] == "sendRichMessage"]
        self.assertEqual(len(rich), 2)  # the three alike, and the NoLTO one on its own
        first = json.loads(rich[0][1]["rich_message"])["blocks"]
        self.assertEqual([b["type"] for b in first].count("table"), 2)  # tables once for the whole group
        self.assertEqual([b["type"] for b in first[-1]["blocks"]].count("document"), 3)
        self.assertEqual(len(rich[0][2]), 3)
        self.assertEqual([name for name, _ in rich[0][2]], ["kernelzip0", "kernelzip1", "kernelzip2"])

    def test_each_zip_sits_under_its_own_root_button(self):
        _, sent = self.run_main(self.specs())
        blocks = json.loads([s for s in sent if s[0] == "sendRichMessage"][0][1]["rich_message"])["blocks"]
        self.assertEqual((blocks[-1]["type"], blocks[-1]["summary"]), ("details", "Download"))
        body = blocks[-1]["blocks"]
        self.assertEqual([b["type"] for b in body], ["buttons", "document"] * 3)
        self.assertTrue(body[0]["buttons"][0]["text"].startswith("KernelSU Manager v1"))
        self.assertTrue(body[2]["buttons"][0]["text"].startswith("KernelSU-Next Manager v1"))
        self.assertEqual(body[4]["buttons"][0], {"text": "Vanilla", "disabled": {}, "style": "primary"})
        self.assertEqual([b["document"]["media"] for b in body if b["type"] == "document"],
                         ["attach://kernelzip0", "attach://kernelzip1", "attach://kernelzip2"])

    def test_a_kernel_that_differs_is_not_folded_into_the_group(self):
        _, sent = self.run_main(self.specs())
        second = json.loads([s for s in sent if s[0] == "sendRichMessage"][1][1]["rich_message"])["blocks"]
        self.assertEqual([b["type"] for b in second[-1]["blocks"]].count("document"), 1)
        self.assertIn("NoLTO", json.dumps(second))

    def test_the_links_row_appears_once_per_message(self):
        import os
        os.environ["RELEASE_URL"], os.environ["RUN_URL"] = "https://example.com/r", "https://example.com/run"
        try:
            _, sent = self.run_main(self.specs())
        finally:
            del os.environ["RELEASE_URL"], os.environ["RUN_URL"]
        blocks = json.loads([s for s in sent if s[0] == "sendRichMessage"][0][1]["rich_message"])["blocks"]
        # the row sits near the top of the message now, not inside the collapsed Download section
        rows = [b for b in blocks if b["type"] == "buttons" and b["buttons"][0]["text"] == "Release"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(blocks.index(rows[0]), 1)
        self.assertFalse(any(b["type"] == "buttons" and b["buttons"][0]["text"] == "Release" for b in blocks[-1]["blocks"]))

    def test_the_first_message_notifies_and_the_rest_are_silent(self):
        _, sent = self.run_main(self.specs())
        rich = [s for s in sent if s[0] == "sendRichMessage"]
        self.assertEqual([s[1]["disable_notification"] for s in rich], ["false", "true"])

    def test_a_single_kernel_keeps_the_single_message_layout(self):
        spec = self.specs()[:1]
        _, sent = self.run_main(spec)
        self.assertEqual(sent[0][2], ("kernelzip", sent[0][2][1]))
        blocks = json.loads(sent[0][1]["rich_message"])["blocks"]
        self.assertEqual([b["type"] for b in blocks], ["table", "pre", "table", "details"])
        self.assertEqual([r[0]["text"] for r in blocks[2]["cells"]],
                         ["SuSFS", "Mountless Engine", "Droidspaces", "Re:Kernel", "NTSync"])

    def test_a_failed_group_falls_back_to_one_plain_document_per_zip(self):
        # chat not found: the group fails, the first kernel on its own fails too, and then every zip goes out as a plain file
        rc, sent = self.run_main(self.specs()[:3], replies=[(False, "Bad Request: chat not found")] * 2)
        self.assertEqual(rc, 0)
        self.assertEqual([s[0] for s in sent], ["sendRichMessage"] * 2 + ["sendDocument"] * 3)

    def test_a_combined_message_telegram_refuses_is_sent_as_separate_rich_messages(self):
        rc, sent = self.run_main(self.specs()[:3], replies=[(False, "Bad Request: too many documents in a rich message")])
        self.assertEqual(rc, 0)
        self.assertEqual([s[0] for s in sent], ["sendRichMessage"] * 4)  # the group, then one each
        self.assertEqual([len(s[2]) if isinstance(s[2], list) else 1 for s in sent], [3, 1, 1, 1])

    def test_separate_rich_messages_that_fail_fall_back_to_plain_files_for_the_rest(self):
        rc, sent = self.run_main(self.specs()[:3], replies=[(False, "Bad Request: x"), (True, ""), (False, "Bad Request: y"), (True, "")])
        self.assertEqual(rc, 0)
        self.assertEqual([s[0] for s in sent], ["sendRichMessage"] * 3 + ["sendDocument", "sendDocument"])

    def test_an_ambiguous_failure_of_a_group_is_not_retried_as_a_rich_message(self):
        _, sent = self.run_main(self.specs()[:3], replies=[(False, "no JSON reply (curl: (28) timed out)")])
        self.assertEqual([s[0] for s in sent].count("sendRichMessage"), 1)

    def test_a_style_rejection_retries_the_whole_group_once_without_colour(self):
        _, sent = self.run_main(self.specs()[:3], replies=[(False, "Bad Request: unsupported field style"), (True, "")])
        rich = [s for s in sent if s[0] == "sendRichMessage"]
        self.assertEqual(len(rich), 2)
        self.assertIn('"style"', rich[0][1]["rich_message"])
        self.assertNotIn('"style"', rich[1][1]["rich_message"])
        self.assertEqual(len(rich[1][2]), 3)

    def test_a_zip_over_the_bot_limit_is_left_out_of_the_group(self):
        old = tg.LIMIT
        tg.LIMIT = 0
        try:
            rc, sent = self.run_main(self.specs()[:2])
        finally:
            tg.LIMIT = old
        self.assertEqual(sent, [])

    def test_the_group_blocks_stay_inside_the_telegram_limits(self):
        many = [(f"z{i}-KSU-v1-6.1.193.zip", dict(BASE, variant=f"V{i}", root=root("KernelSU", "tiann/KernelSU"))) for i in range(12)]
        _, sent = self.run_main(many)
        msg = sent[0][1]["rich_message"]
        self.assertLess(len(json.loads(msg)["blocks"]), 500)
        self.assertLess(len(msg), 32768)

    def test_call_accepts_one_file_or_several(self):
        seen = []
        old = tg.subprocess.run
        tg.subprocess.run = lambda cmd, **kw: seen.append(cmd) or type("R", (), {"stdout": '{"ok": true}', "stderr": ""})()
        try:
            tg.call("m", {"a": "b"}, ("one", "/tmp/x.zip"))
            tg.call("m", {"a": "b"}, [("n0", "/tmp/0.zip"), ("n1", "/tmp/1.zip")])
        finally:
            tg.subprocess.run = old
        self.assertEqual([c for c in seen[0] if c.startswith("one=")], ["one=@/tmp/x.zip"])
        self.assertEqual([c for c in seen[1] if "=@" in c], ["n0=@/tmp/0.zip", "n1=@/tmp/1.zip"])


class Presentation(unittest.TestCase):
    def test_the_toolchain_shows_its_registry_name_and_version(self):
        meta = dict(FULL, compiler="Android (10087095, +pgo, based on r487747) clang 17.0.2",
                    toolchain={"id": "aosp", "label": "AOSP Clang", "version": "17.0.2"})
        self.assertEqual(rows(meta)["Toolchain"], "AOSP Clang 17.0.2")
        self.assertIn("Toolchain: AOSP Clang 17.0.2", tg.fallback_caption(meta))

    def test_metadata_without_a_toolchain_record_keeps_the_compiler_line(self):
        self.assertEqual(rows(dict(FULL, compiler="Neutron clang 24.0.0git"))["Toolchain"], "Neutron Clang 24.0.0")

    def test_the_builder_row_links_to_the_repository_that_builds(self):
        import os
        os.environ["SOURCE_REPO"] = "sandtomatowich-hubexe/HyperCore"
        try:
            t1 = tg.build_blocks(FULL, "x.zip", "kernelzip")[0]["cells"]
        finally:
            del os.environ["SOURCE_REPO"]
        label, content = t1[1]
        self.assertEqual(label["text"], "Builder")
        self.assertEqual(_content(content)["url"], "https://github.com/sandtomatowich-hubexe/HyperCore")
        self.assertEqual(_content(content)["text"], "HyperCore")

    def test_without_a_builder_repository_there_is_no_builder_row(self):
        self.assertNotIn("Builder", rows(FULL))

    def test_the_kernel_source_rows_are_not_relabelled(self):
        self.assertTrue(any(k.startswith("Source") for k in rows(FULL)))


if __name__ == "__main__":
    unittest.main()
