import tempfile
import unittest
from pathlib import Path

from rage import aggregate, pipeline, store
from rage.lexicon import Lexicon


class ReportSummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "rage.sqlite"
        pipeline.ingest_turn(
            self.db,
            {
                "session": "report-1",
                "model": "gpt-test",
                "user_text": "傻逼，又错了！！！你自己看看",
                "assistant_text": "抱歉，我理解错了。",
                "ts": "2026-12-09T14:00:00Z",
            },
        )
        pipeline.ingest_turn(
            self.db,
            {
                "session": "report-2",
                "model": "claude-test",
                "user_text": "算了，我自己写。",
                "assistant_text": "好的。",
                "ts": "2026-12-10T02:30:00Z",
            },
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_summary_has_report_dimensions(self):
        conn = store.connect(self.db)
        try:
            data = aggregate.summary(conn, days=None, labels=Lexicon.load().labels)
        finally:
            conn.close()

        self.assertEqual(data["human_messages"], 2)
        self.assertEqual(data["human_conversations"], 2)
        self.assertEqual(len(data["heatmap"]), 7)
        self.assertTrue(all(len(row) == 24 for row in data["heatmap"]))
        self.assertEqual(sum(sum(row) for row in data["heatmap"]), data["events"])
        self.assertGreaterEqual(data["category_counts"].get("profanity", 0), 1)
        self.assertIsNone(data["previous"])
        self.assertTrue(data["models"])
        self.assertTrue(all(model["first_seen"] for model in data["models"]))
        self.assertTrue(data["top_cases"])
        self.assertTrue(data["top_cases"][0]["match_terms"])

    def test_previous_window_and_peak(self):
        conn = store.connect(self.db)
        try:
            data = aggregate.summary(conn, days=30, labels=Lexicon.load().labels)
        finally:
            conn.close()

        self.assertIsNotNone(data["previous"])
        self.assertIn("category_counts", data["previous"])
        self.assertIn("apology", data["previous"])
        if data["heat_peak"]:
            weekday = data["heat_peak"]["weekday"]
            hour = data["heat_peak"]["hour"]
            self.assertEqual(
                data["heatmap"][weekday][hour],
                data["heat_peak"]["count"],
            )


if __name__ == "__main__":
    unittest.main()
