import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github" / "scripts"))
import telegram_release as t


class PreUpload(unittest.TestCase):
    def test_a_group_too_big_for_one_request_is_sent_by_file_id(self):
        rich = []

        def call(method, fields, upload=None):
            t.LAST_REPLY.clear()
            if method == "sendDocument":
                t.LAST_REPLY.update({"result": {"message_id": 1, "document": {"file_id": "ID-" + upload[1]}}})
            if method == "sendRichMessage":
                if upload:
                    return False, "Request Entity Too Large"
                rich.append(json.loads(fields["rich_message"])["blocks"])
            return True, ""

        items = [(f"z{i}.zip", {"linux": "6.1.1", "root": {}, "features": {}}) for i in range(4)]
        with mock.patch.object(t, "call", call), mock.patch.object(t.time, "sleep"), mock.patch.dict(t.STAGED, clear=True):
            t.Sender().post(items, False)
        self.assertEqual(len(rich), 1)
        media = [b["document"]["media"] for b in rich[0][-1]["blocks"] if b["type"] == "document"]
        self.assertEqual(media, [f"ID-z{i}.zip" for i in range(4)])


if __name__ == "__main__":
    unittest.main()
