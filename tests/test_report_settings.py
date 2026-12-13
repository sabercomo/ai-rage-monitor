import json
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from rage.lexicon import Lexicon
from rage.server import Handler, RageHTTPServer


class ReportSettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "unused.sqlite"
        self.lexicon = Path(tmp.name) / "lexicon_user.json"
        env = patch.dict(os.environ, RAGE_LEXICON=str(self.lexicon))
        env.start()
        self.addCleanup(env.stop)
        server = RageHTTPServer(("127.0.0.1", 0), Handler, db_path=self.db, token="test")
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.client = HTTPConnection(*server.server_address, timeout=3)
        self.addCleanup(self.client.close)

    def post(self, path, data, *, status=200, token="test"):
        headers = {"X-Rage-Token": token, "Content-Type": "application/json"}
        self.client.request("POST", path, json.dumps(data), headers)
        response = self.client.getresponse()
        payload = json.loads(response.read())
        self.assertEqual(response.status, status, payload)
        return payload

    def test_score_is_authenticated_read_only_and_matches_the_core(self):
        for text in ("Claude，你个废物！", "Fxxk Dario", "Fxxk A➗", "又错了，重写！！"):
            result = self.post("/api/score", {"text": text})
            expected = Lexicon.load().score(text)
            self.assertEqual(result, {
                "score": expected.score, "is_event": expected.is_event, "matches": expected.matches
            })
        for invalid in (None, 123, "  ", "字" * 501):
            self.post("/api/score", {"text": invalid}, status=400)
        self.post("/api/score", {"text": "测试"}, status=401, token="")
        self.assertFalse(self.db.exists())
        self.assertFalse(self.lexicon.exists())

    def test_word_chips_preserve_other_rules_and_apply_to_next_test(self):
        rules = {"patterns": {"doubt": ["测试[甲乙]"]}, "safe_patterns": ["测试丙"]}
        self.post("/api/lexicon", {"lexicon": rules})
        term = {"category": "profanity", "term": "把我整笑啦"}
        added = self.post("/api/lexicon", {"action": "add", **term})
        self.assertEqual(added["custom_terms"]["profanity"], [term["term"]])
        self.assertTrue(self.post("/api/score", {"text": term["term"]})["is_event"])
        self.assertIn("notice", self.post("/api/lexicon", {"action": "add", **term}))
        self.post("/api/lexicon", {"action": "remove", **term})
        self.assertFalse(self.post("/api/score", {"text": term["term"]})["is_event"])
        saved = json.loads(self.lexicon.read_text())
        for key, value in rules.items():
            self.assertEqual(saved[key], value)
        self.assertFalse(self.db.exists())
