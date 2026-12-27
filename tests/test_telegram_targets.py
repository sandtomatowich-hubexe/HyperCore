#!/usr/bin/env python3
"""Several Telegram targets (chats, channels, forum topics) and the handling of a request that is too big. The Bot API is
scripted: tg.call is replaced, nothing is sent."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".github/scripts"))
os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("CHAT_ID", "-1001111111111")
import telegram_release as tg  # noqa: E402

FIRST = "-1001111111111"
SECOND = "-1002222222222"
THIRD = "@hypercore_builds"


def meta(name, repo="tiann/KernelSU"):
    return {"linux": "6.1.193", "source_repo": "android/common", "source_branch": "android14-6.1-lts", "commit": "a" * 40, "compiler": "clang 17",
            "lto": "thinLTO", "features": {}, "feature_status": {}, "skipped_optional": [], "variant": name,
            "root": {"name": name, "repo": repo, "version": "v1", "count": "10"}}


class Env:
    """Set environment variables and module settings for one test and restore them afterwards."""

    def __init__(self, **env):
        self.env, self.saved = env, {}

    def __enter__(self):
        for k in list(os.environ):
            if k.startswith(("TELEGRAM_TARGETS", "CHAT_ID_", "TOPIC_ID_")):
                self.saved[k] = os.environ.pop(k)
        self.chat, self.topic = tg.CHAT, tg.TOPIC
        tg.CHAT, tg.TOPIC = self.env.pop("CHAT", FIRST), self.env.pop("TOPIC", "")
        for k, v in self.env.items():
            self.saved.setdefault(k, os.environ.get(k))
            os.environ[k] = v
        return self

    def __exit__(self, *a):
        tg.CHAT, tg.TOPIC = self.chat, self.topic
        for k in list(os.environ):
            if k.startswith(("TELEGRAM_TARGETS", "CHAT_ID_", "TOPIC_ID_")):
                del os.environ[k]
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class Parsing(unittest.TestCase):
    def test_every_written_form_is_understood(self):
        got, bad = tg.parse_targets(f"{SECOND}/55\n{THIRD}\n-1003333333333:7, -1004444444444 ; @topic_chat/9")
        self.assertEqual(bad, [])
        self.assertEqual(got, [(SECOND, "55"), (THIRD, ""), ("-1003333333333", "7"), ("-1004444444444", ""), ("@topic_chat", "9")])

    def test_blank_input_is_no_targets(self):
        self.assertEqual(tg.parse_targets(""), ([], []))
        self.assertEqual(tg.parse_targets(" \n , ; "), ([], []))
        self.assertEqual(tg.parse_targets(None), ([], []))

    def test_bad_entries_are_reported_by_position_and_never_by_value(self):
        got, bad = tg.parse_targets(f"{SECOND}\nnot-a-chat\n{THIRD}/abc\n12")
        self.assertEqual(got, [(SECOND, "")])
        self.assertEqual(bad, ["entry 2 is not a chat id or @channel name", "entry 3 has a thread id that is not a number",
                               "entry 4 is not a chat id or @channel name"])
        for line in bad:
            self.assertNotIn("not-a-chat", line)
            self.assertNotIn("abc", line)

    def test_a_chat_id_is_never_printed_whole(self):
        self.assertEqual(tg.mask((FIRST, "")), "chat ...1111")
        self.assertEqual(tg.mask((SECOND, "55")), "chat ...2222 topic 55")
        self.assertNotIn("100222", tg.mask((SECOND, "55")))


class Targets(unittest.TestCase):
    def test_the_existing_secrets_are_the_first_target(self):
        with Env(CHAT=FIRST, TOPIC="12"):
            self.assertEqual(tg.build_targets(), ([(FIRST, "12")], []))

    def test_extra_targets_come_from_the_list_and_from_numbered_pairs(self):
        with Env(TELEGRAM_TARGETS=f"{SECOND}/55", CHAT_ID_2="@more_builds", TOPIC_ID_2="3", CHAT_ID_5="-1005555555555"):
            targets, problems = tg.build_targets()
        self.assertEqual(problems, [])
        self.assertEqual(targets, [(FIRST, ""), (SECOND, "55"), ("@more_builds", "3"), ("-1005555555555", "")])

    def test_the_same_target_twice_is_one_target(self):
        with Env(TELEGRAM_TARGETS=f"{FIRST}\n{SECOND}/5\n{SECOND}/5", CHAT_ID_2=SECOND, TOPIC_ID_2="5"):
            self.assertEqual(tg.build_targets()[0], [(FIRST, ""), (SECOND, "5")])

    def test_the_same_chat_with_another_topic_is_another_target(self):
        with Env(TELEGRAM_TARGETS=f"{FIRST}/8"):
            self.assertEqual(tg.build_targets()[0], [(FIRST, ""), (FIRST, "8")])

    def test_a_bad_numbered_pair_is_named_by_its_secret(self):
        with Env(CHAT_ID_3="nonsense"):
            targets, problems = tg.build_targets()
        self.assertEqual(targets, [(FIRST, "")])
        self.assertEqual(problems, ["CHAT_ID_3: is not a chat id or @channel name"])

    def test_without_any_chat_there_is_nothing_to_post_to(self):
        with Env(CHAT=""):
            self.assertEqual(tg.build_targets(), ([], []))


class Run:
    """A scripted Bot API. fail_for: chat ids whose every call fails; too_big: a request with more files than this is refused."""

    def __init__(self, zips=3, fail_for=(), too_big=None, style_reject_for=()):
        self.zips, self.fail_for, self.too_big, self.style_reject_for = zips, set(fail_for), too_big, set(style_reject_for)
        self.sent = []

    def call(self, method, fields, upload=None):
        files = len(upload) if isinstance(upload, list) else (1 if upload else 0)
        self.sent.append(dict(method=method, chat=fields.get("chat_id"), thread=fields.get("message_thread_id"),
                              files=files, silent=fields.get("disable_notification"), styled='"style"' in fields.get("rich_message", "")))
        if fields.get("chat_id") in self.fail_for:
            return False, "Bad Request: chat not found"
        if self.too_big is not None and files > self.too_big:
            return False, "Request Entity Too Large"
        if fields.get("chat_id") in self.style_reject_for and '"style"' in fields.get("rich_message", ""):
            return False, "Bad Request: unsupported field style"
        return True, ""

    def run(self, result="success"):
        d = tempfile.mkdtemp()
        for i in range(self.zips):
            name = f"z{i}-KSU-v1-6.1.193.zip"
            Path(d, name).write_bytes(b"x")
            Path(d, name[:-4] + ".meta.json").write_text(json.dumps(meta(f"Root{i}")))
        old = (tg.call, tg.ART, tg.time.sleep)
        tg.call, tg.ART, tg.time.sleep = self.call, d, lambda s: None
        out = io.StringIO()
        os.environ["BUILD_RESULT"] = result
        try:
            with contextlib.redirect_stdout(out):
                rc = tg.main()
        finally:
            tg.call, tg.ART, tg.time.sleep = old
            os.environ.pop("BUILD_RESULT", None)
        return rc, out.getvalue()


class MultiTarget(unittest.TestCase):
    def test_every_target_gets_the_same_posts_with_its_own_chat_and_topic(self):
        with Env(TELEGRAM_TARGETS=f"{SECOND}/55\n{THIRD}"):
            r = Run(zips=2)
            rc, _ = r.run()
        self.assertEqual(rc, 0)
        by = {}
        for s in r.sent:
            by.setdefault((s["chat"], s["thread"]), []).append(s["method"])
        self.assertEqual(by, {(FIRST, None): ["sendRichMessage"], (SECOND, "55"): ["sendRichMessage", "closeForumTopic"], (THIRD, None): ["sendRichMessage"]})

    def test_the_first_target_is_served_first_and_completely(self):
        with Env(TELEGRAM_TARGETS=SECOND):
            r = Run(zips=1)
            r.run()
        self.assertEqual([s["chat"] for s in r.sent], [FIRST, SECOND])

    def test_a_target_that_fails_does_not_stop_the_others_but_the_run_reports_it(self):
        with Env(TELEGRAM_TARGETS=f"{SECOND}\n{THIRD}"):
            r = Run(zips=1, fail_for=[SECOND])
            rc, out = r.run()
        self.assertEqual(rc, 1)
        self.assertIn("Posting failed for: chat ...2222", out)
        self.assertNotIn("(every target)", out)
        self.assertTrue(any(s["chat"] == THIRD and s["method"] == "sendRichMessage" for s in r.sent))
        self.assertTrue(any(s["chat"] == FIRST for s in r.sent))

    def test_when_every_target_fails_the_run_says_so(self):
        with Env(TELEGRAM_TARGETS=SECOND):
            rc, out = Run(zips=1, fail_for=[FIRST, SECOND]).run()
        self.assertEqual(rc, 1)
        self.assertIn("(every target)", out)

    def test_the_log_never_contains_a_whole_chat_id(self):
        with Env(TELEGRAM_TARGETS=f"{SECOND}/55\nbad entry"):
            rc, out = Run(zips=1, fail_for=[SECOND]).run()
        for whole in (FIRST, SECOND, "1002222222222", "1001111111111"):
            self.assertNotIn(whole, out)
        self.assertIn("Telegram target ignored: entry 2", out)

    def test_a_bad_entry_does_not_stop_the_good_ones(self):
        with Env(TELEGRAM_TARGETS=f"garbage\n{SECOND}"):
            r = Run(zips=1)
            rc, _ = r.run()
        self.assertEqual(rc, 0)
        self.assertEqual({s["chat"] for s in r.sent}, {FIRST, SECOND})

    def test_the_state_of_one_target_does_not_leak_into_the_next(self):
        # the first chat rejects the button colours; the second must start with colours again
        with Env(TELEGRAM_TARGETS=SECOND):
            r = Run(zips=1, style_reject_for=[FIRST])
            rc, _ = r.run()
        self.assertEqual(rc, 0)
        first = [s for s in r.sent if s["chat"] == FIRST]
        second = [s for s in r.sent if s["chat"] == SECOND]
        self.assertEqual([s["styled"] for s in first], [True, False])
        self.assertEqual([s["styled"] for s in second], [True])

    def test_the_status_message_goes_to_every_target(self):
        with Env(TELEGRAM_TARGETS=SECOND):
            r = Run(zips=1)
            r.run(result="failure")
        status = [s for s in r.sent if s["method"] == "sendMessage"]
        self.assertEqual({s["chat"] for s in status}, {FIRST, SECOND})

    def test_one_target_behaves_exactly_as_before(self):
        with Env():
            r = Run(zips=3)
            rc, out = r.run()
        self.assertEqual(rc, 0)
        self.assertEqual(len(r.sent), 1)
        self.assertNotIn("Posting to target", out)

    def test_the_workflow_hands_the_target_secrets_to_the_sender(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        for name in ("CHAT_ID", "TOPIC_ID", "TELEGRAM_TARGETS", "CHAT_ID_2", "TOPIC_ID_2"):
            self.assertIn(f"{name}: ${{{{ secrets.{name} || vars.{name} }}}}", wf, name)


class TooBig(unittest.TestCase):
    """The splitting that remains when pre-uploading is off or does not work."""

    def setUp(self):
        os.environ["TELEGRAM_PRE_UPLOAD"] = "false"
        self.addCleanup(os.environ.pop, "TELEGRAM_PRE_UPLOAD", None)

    def test_a_request_that_is_too_big_is_split_in_halves_until_it_fits(self):
        with Env():
            r = Run(zips=8, too_big=2)
            rc, out = r.run()
        self.assertEqual(rc, 0)
        delivered = [s for s in r.sent if s["method"] == "sendRichMessage" and s["files"] <= 2]
        self.assertEqual(sum(s["files"] for s in delivered), 8)   # every zip went out exactly once
        self.assertFalse(any(s["method"] == "sendDocument" for s in r.sent))  # rich messages stayed rich
        self.assertIn("too big for one message", out)

    def test_the_first_part_notifies_and_the_rest_are_silent(self):
        with Env():
            r = Run(zips=4, too_big=2)
            r.run()
        ok = [s for s in r.sent if s["files"] <= 2]
        self.assertEqual([s["silent"] for s in ok], ["false", "true"])

    def test_a_request_that_fits_is_not_split(self):
        with Env():
            r = Run(zips=3, too_big=10)
            r.run()
        self.assertEqual(len(r.sent), 1)
        self.assertEqual(r.sent[0]["files"], 3)

    def test_a_single_zip_that_is_too_big_falls_back_to_plain_files(self):
        with Env():
            r = Run(zips=1, too_big=0)
            rc, _ = r.run()
        self.assertEqual([s["method"] for s in r.sent], ["sendRichMessage", "sendDocument"])

    def test_splitting_does_not_turn_rich_messages_off_for_the_next_group(self):
        with Env():
            r = Run(zips=4, too_big=2)
            r.run()
        self.assertEqual(len([s for s in r.sent if s["method"] == "sendDocument"]), 0)

    def test_the_decision_function(self):
        self.assertTrue(tg.is_too_large("Request Entity Too Large"))
        self.assertTrue(tg.is_too_large("Payload Too Large"))
        self.assertFalse(tg.is_too_large("Bad Request: chat not found"))
        self.assertFalse(tg.is_too_large("no JSON reply (curl: (28) timed out)"))
        self.assertFalse(tg.is_too_large(""))
        self.assertFalse(tg.is_too_large(None))

    def test_too_big_is_handled_for_every_target_separately(self):
        with Env(TELEGRAM_TARGETS=SECOND):
            r = Run(zips=4, too_big=2)
            rc, _ = r.run()
        self.assertEqual(rc, 0)
        for chat in (FIRST, SECOND):
            got = sum(s["files"] for s in r.sent if s["chat"] == chat and s["files"] <= 2 and s["method"] == "sendRichMessage")
            self.assertEqual(got, 4, chat)


if __name__ == "__main__":
    unittest.main()
