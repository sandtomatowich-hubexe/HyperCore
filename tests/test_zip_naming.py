#!/usr/bin/env python3
"""Zip names, the LTO matrix and Telegram topic closing."""

import importlib.util
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tg = load("telegram_release_zip", ".github/scripts/telegram_release.py")
matrix = load("generate_matrix_zip", "py/generate-matrix.py")


def name(ksu, lto="fullLTO", susfs=False, compat=False, nods=False):
    script = (f'source "{ROOT}/functions.sh"\nsusfs_included() {{ {"true" if susfs else "false"}; }}\n'
              f'KSU={ksu} LTO={lto} KSU_COMPAT={str(compat).lower()} C_LTO=false No_DS={str(nods).lower()}\n'
              'LINUX_VERSION=6.1.196 RUN_NUM=-r75\nzip_name\n')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout.strip()


class ZipNames(unittest.TestCase):
    def test_the_requested_format(self):
        self.assertEqual(name("SKSU", susfs=True), "6.1.196-AK3-SukiSU+SuSFS-C75.zip")

    def test_every_lto_mode_has_its_own_name(self):
        self.assertEqual(name("BSU", "thinLTO", susfs=True), "6.1.196-AK3-BakaSU+SuSFS-ThinLTO-C75.zip")
        self.assertEqual(name("BSU", "noneLTO", susfs=True), "6.1.196-AK3-BakaSU+SuSFS-NoLTO-C75.zip")

    def test_compat_is_named_as_built_without_lto(self):
        self.assertEqual(name("BSU", susfs=True, compat=True, nods=True),
                         "6.1.196-AK3-Compat+BakaSU+SuSFS+NoDS-NoLTO-C75.zip")

    def test_telegram_reads_the_name_back(self):
        m = tg.ZIP.match("6.1.196-AK3-KernelSU-Next+SuSFS-ThinLTO-C75.zip")
        self.assertEqual(m.groups(), ("6.1.196", "KernelSU-Next+SuSFS", "-ThinLTO", "75"))


class LtoMatrix(unittest.TestCase):
    def entries(self, lto, build_all=True):
        env = {"LTO": lto, "KERNEL_VERSION": "6.1", "BUILD_ALL": str(build_all).lower(), "ALLOWED_LINES": "6.1"}
        with mock.patch.dict(os.environ, env, clear=True):
            return matrix.generate_matrix()["include"]

    def test_all_builds_each_variant_in_three_modes_and_compat_once(self):
        got = self.entries("All")
        ksu = [e["LTO"] for e in got if e["name"].startswith("6.1-KSU+SUSFS")]
        self.assertEqual(ksu, ["fullLTO", "thinLTO", "noneLTO"])
        compat = [e for e in got if e["KSU_COMPAT"] == "true"]
        self.assertEqual({e["LTO"] for e in compat}, {"noneLTO"})
        self.assertEqual(len(compat), len({e["name"] for e in compat}))
        self.assertFalse([e for e in got if e["KSU"] == "vnlto"])
        self.assertEqual(len(got), len({e["name"] for e in got}))

    def test_a_single_mode_keeps_the_old_job_names(self):
        got = self.entries("thinLTO")
        self.assertIn("6.1-KSU+SUSFS", [e["name"] for e in got])
        self.assertEqual({e["LTO"] for e in got if e["KSU_COMPAT"] == "true" or e["KSU"] == "vnlto"}, {"noneLTO"})

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            self.entries("superLTO")


class Topic(unittest.TestCase):
    def run_close(self, topic, env=None, replies=None):
        calls = []

        def fake(method, fields, upload=None):
            calls.append((method, fields.get("message_thread_id")))
            return True, ""

        with mock.patch.object(tg, "_request", fake), mock.patch.object(tg, "_CURRENT", ("-100123456", topic)), \
                mock.patch.dict(os.environ, env or {}):
            tg.close_topic()
        return calls

    def test_a_topic_is_closed(self):
        self.assertEqual(self.run_close("7"), [("closeForumTopic", "7")])

    def test_a_chat_without_a_topic_and_the_off_switch(self):
        self.assertEqual(self.run_close(""), [])
        self.assertEqual(self.run_close("7", {"TELEGRAM_CLOSE_TOPIC": "false"}), [])

    def test_a_closed_topic_is_reopened_and_the_post_retried_once(self):
        calls, replies = [], iter([(False, "Bad Request: TOPIC_CLOSED"), (True, ""), (True, "")])

        def fake(method, fields, upload=None):
            calls.append(method)
            return next(replies)

        with mock.patch.object(tg, "_request", fake):
            ok, _ = tg.call("sendMessage", {"chat_id": "1", "message_thread_id": "7", "text": "x"})
        self.assertTrue(ok)
        self.assertEqual(calls, ["sendMessage", "reopenForumTopic", "sendMessage"])


if __name__ == "__main__":
    unittest.main()
