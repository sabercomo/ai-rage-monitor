import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from rage import store
from rage.lexicon import Lexicon
from rage.server import Handler, RageHTTPServer


class ReportSettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "unused.sqlite"
        self.lexicon = Path(tmp.name) / "lexicon_user.json"
        self.prefs = Path(tmp.name) / "prefs.json"
        env = patch.dict(
            os.environ,
            RAGE_LEXICON=str(self.lexicon),
            RAGE_PREFS=str(self.prefs),
        )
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

    def get(self, path, *, status=200, token="test"):
        headers = {"X-Rage-Token": token} if token else {}
        self.client.request("GET", path, headers=headers)
        response = self.client.getresponse()
        payload = json.loads(response.read())
        self.assertEqual(response.status, status, payload)
        return payload

    def post(self, path, data, *, status=200, token="test"):
        headers = {"X-Rage-Token": token, "Content-Type": "application/json"}
        self.client.request("POST", path, json.dumps(data), headers)
        response = self.client.getresponse()
        payload = json.loads(response.read())
        self.assertEqual(response.status, status, payload)
        return payload

    def test_prefs_roundtrip_validation_and_badge_summary(self):
        defaults = self.get("/api/prefs")
        self.assertEqual(defaults["default_range"], "7d")
        self.assertEqual(defaults["remember_last"], False)
        self.assertEqual(defaults["menubar_badge"], "7d")
        self.assertEqual(defaults["resolved_badge_range"], "7d")

        self.get("/api/prefs", status=401, token="")

        updated = self.post(
            "/api/prefs",
            {"default_range": "30d", "remember_last": True, "menubar_badge": "follow"},
        )
        self.assertEqual(updated["default_range"], "30d")
        self.assertEqual(updated["remember_last"], True)
        self.assertEqual(updated["menubar_badge"], "follow")
        self.assertEqual(updated["resolved_badge_range"], "30d")
        self.assertTrue(self.prefs.exists())
        self.assertEqual(json.loads(self.prefs.read_text(encoding="utf-8"))["default_range"], "30d")
        if os.name == "posix":
            self.assertEqual(self.prefs.stat().st_mode & 0o777, 0o600)

        self.post("/api/prefs", {"default_range": "bad"}, status=400)
        self.post("/api/prefs", {"menubar_badge": "bad"}, status=400)

        badge_summary = self.get("/api/summary?compact=1&badge=1")
        self.assertEqual(badge_summary["badge_range"], "30d")
        self.assertEqual(badge_summary["range_key"], "30d")

        self.post("/api/prefs", {"menubar_badge": "today"})
        today_badge = self.get("/api/summary?compact=1&badge=1")
        self.assertEqual(today_badge["badge_range"], "today")
        self.assertEqual(today_badge["range_key"], "today")

        custom = self.get(
            "/api/summary?range=custom&from=2026-12-09&to=2026-12-10&sources=claude_code,codex"
        )
        self.assertEqual(custom["range_key"], "custom")
        self.assertEqual(custom["date_from"], "2026-12-09")
        self.assertEqual(custom["date_to"], "2026-12-10")
        self.assertEqual(custom["selected_sources"], ["claude_code", "codex"])

        self.get("/api/summary?from=2026-12-10&to=2026-12-09", status=400)

    def test_concurrent_prefs_updates_preserve_both_settings(self):
        start = threading.Barrier(2)

        def save(patch):
            start.wait()
            store.save_prefs(patch, self.prefs)

        with ThreadPoolExecutor(max_workers=2) as pool:
            period = pool.submit(save, {"default_range": "30d"})
            badge = pool.submit(save, {"menubar_badge": "today"})
            period.result()
            badge.result()

        saved = self.get("/api/prefs")
        self.assertEqual(saved["default_range"], "30d")
        self.assertEqual(saved["menubar_badge"], "today")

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
        saved = json.loads(self.lexicon.read_text(encoding="utf-8"))
        for key, value in rules.items():
            self.assertEqual(saved[key], value)
        self.assertFalse(self.db.exists())
