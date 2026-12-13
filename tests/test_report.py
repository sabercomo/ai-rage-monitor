import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rage import aggregate, pipeline, store
from rage.lexicon import Lexicon


def _iso_days_ago(days_ago: int, hour: int = 12, minute: int = 0) -> str:
    local_now = datetime.now().astimezone()
    target = (local_now - timedelta(days=days_ago)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    return target.astimezone(timezone.utc).isoformat()


def _set_session_source(db: Path, session_prefix: str, source: str) -> None:
    conn = store.connect(db)
    try:
        conn.execute(
            "UPDATE conversations SET source = ? WHERE source_id LIKE ?",
            (source, f"{session_prefix}%"),
        )
        conn.execute(
            "UPDATE messages SET source = ? WHERE conversation_id IN "
            "(SELECT id FROM conversations WHERE source_id LIKE ?)",
            (source, f"{session_prefix}%"),
        )
        conn.commit()
    finally:
        conn.close()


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

    def test_time_range_presets_custom_dates_and_multi_source(self):
        db = Path(self.tmp.name) / "ranges.sqlite"
        # Today (claude_code: 2 msgs, 1 rage; codex: 1 msg, 0 rage)
        pipeline.ingest_turn(
            db,
            {
                "session": "cc-today-1",
                "model": "claude-opus-5-5",
                "user_text": "傻逼，又错了！！！你自己看看",
                "assistant_text": "抱歉。",
                "ts": _iso_days_ago(0, hour=10),
            },
        )
        pipeline.ingest_turn(
            db,
            {
                "session": "cc-today-2",
                "model": "claude-opus-5-5",
                "user_text": "帮我把按钮颜色调亮一点",
                "assistant_text": "好的。",
                "ts": _iso_days_ago(0, hour=11),
            },
        )
        pipeline.ingest_turn(
            db,
            {
                "session": "cx-today-1",
                "model": "gpt-6.2-sol",
                "user_text": "请检查一下这个配置文件",
                "assistant_text": "没问题。",
                "ts": _iso_days_ago(0, hour=12),
            },
        )
        # 3 days ago (codex: 1 rage)
        pipeline.ingest_turn(
            db,
            {
                "session": "cx-d3",
                "model": "gpt-6.2-sol",
                "user_text": "垃圾东西，重写！！！",
                "assistant_text": "抱歉。",
                "ts": _iso_days_ago(3, hour=15),
            },
        )
        # 20 days ago (magpie: 1 msg)
        pipeline.ingest_turn(
            db,
            {
                "session": "mp-d20",
                "model": "deepseek-test",
                "user_text": "看一下这段日志",
                "assistant_text": "好的。",
                "ts": _iso_days_ago(20, hour=16),
            },
        )
        # 60 days ago (claude_code: 1 msg)
        pipeline.ingest_turn(
            db,
            {
                "session": "cc-d60",
                "model": "claude-opus-5-5",
                "user_text": "帮我补个单测",
                "assistant_text": "好的。",
                "ts": _iso_days_ago(60, hour=14),
            },
        )
        _set_session_source(db, "cc-", "claude_code")
        _set_session_source(db, "cx-", "codex")

        labels = Lexicon.load().labels
        conn = store.connect(db)
        try:
            today = aggregate.summary(conn, range_key="today", labels=labels)
            self.assertEqual(today["range_key"], "today")
            self.assertEqual(today["period_days_span"], 1)
            self.assertEqual(today["human_messages"], 3)
            self.assertEqual(today["events"], 1)
            self.assertEqual(today["series_unit"], "小时")
            self.assertEqual(len(today["series"]), 24)
            self.assertEqual(sum(today["hourly_24"]), 1)

            week = aggregate.summary(conn, range_key="7d", labels=labels)
            self.assertEqual(week["human_messages"], 4)
            self.assertEqual(week["events"], 2)
            self.assertEqual(week["series_unit"], "日")
            self.assertEqual(len(week["series"]), 7)
            self.assertIsNotNone(week["previous"])

            month = aggregate.summary(conn, range_key="30d", labels=labels)
            self.assertEqual(month["human_messages"], 5)
            self.assertEqual(month["series_unit"], "日")
            self.assertEqual(len(month["series"]), 30)

            quarter = aggregate.summary(conn, range_key="90d", labels=labels)
            self.assertEqual(quarter["human_messages"], 6)
            self.assertEqual(quarter["series_unit"], "周")

            all_data = aggregate.summary(conn, range_key="all", labels=labels)
            self.assertEqual(all_data["human_messages"], 6)
            self.assertIsNone(all_data["period_index"])
            self.assertEqual(all_data["period_index_mode"], "all")
            self.assertIsNone(all_data["previous"])

            # Custom single day and range
            d3 = (datetime.now().astimezone().date() - timedelta(days=3)).isoformat()
            d0 = datetime.now().astimezone().date().isoformat()
            single = aggregate.summary(conn, date_from=d3, date_to=d3, labels=labels)
            self.assertEqual(single["period_days_span"], 1)
            self.assertEqual(single["series_unit"], "小时")
            self.assertEqual(single["human_messages"], 1)
            self.assertEqual(single["events"], 1)

            span = aggregate.summary(conn, date_from=d3, date_to=d0, labels=labels)
            self.assertEqual(span["period_days_span"], 4)
            self.assertEqual(span["human_messages"], 4)

            with self.assertRaises(ValueError):
                aggregate.summary(conn, date_from=d0, date_to=d3, labels=labels)

            # Multi-source filter preserves all_sources_in_period counts
            cc_only = aggregate.summary(conn, range_key="7d", sources=["claude_code"], labels=labels)
            self.assertEqual(cc_only["selected_sources"], ["claude_code"])
            self.assertEqual(cc_only["human_messages"], 2)
            in_period_map = {item["source"]: item["messages"] for item in cc_only["all_sources_in_period"]}
            self.assertEqual(in_period_map.get("claude_code"), 2)
            self.assertEqual(in_period_map.get("codex"), 2)

            both = aggregate.summary(conn, range_key="7d", sources=["claude_code", "codex"], labels=labels)
            self.assertEqual(both["selected_sources"], ["claude_code", "codex"])
            self.assertEqual(both["human_messages"], 4)
        finally:
            conn.close()

    def test_honest_period_index_and_small_sample_models(self):
        db = Path(self.tmp.name) / "index.sqlite"
        # Populate 6 consecutive 7-day windows: current window has 6 msgs (3 rage = 50%),
        # 5 prior windows each have 6 msgs (0..2 rage).
        for step in range(6):
            base_day = step * 7 + 1
            rage_count = 3 if step == 0 else (step % 2)
            for idx in range(6):
                is_rage = idx < rage_count
                pipeline.ingest_turn(
                    db,
                    {
                        "session": f"hist-{step}-{idx}",
                        "model": "gpt-6.2-sol" if idx < 4 else "claude-opus-5-5",
                        "user_text": "傻逼，又错了！！！你自己看看" if is_rage else f"正常需求说明 {step}-{idx}",
                        "assistant_text": "好的。",
                        "ts": _iso_days_ago(base_day + (idx % 5), hour=10 + idx),
                    },
                )

        labels = Lexicon.load().labels
        conn = store.connect(db)
        try:
            # Empty custom window far in the past
            empty = aggregate.summary(conn, date_from="2020-01-01", date_to="2020-01-07", labels=labels)
            self.assertIsNone(empty["period_index"])
            self.assertEqual(empty["period_index_mode"], "empty")

            # Small sample (<5 msgs) in 1-day window
            today_small = aggregate.summary(conn, range_key="today", labels=labels)
            self.assertIsNone(today_small["period_index"])
            self.assertEqual(today_small["period_index_mode"], "empty")

            # 7d window with >= 4 comparable equal-length historical periods -> honest percentile
            week = aggregate.summary(conn, range_key="7d", labels=labels)
            self.assertEqual(week["period_index_mode"], "percentile")
            self.assertGreaterEqual(week["comparable_periods"], 4)
            self.assertIsNotNone(week["period_index"])
            self.assertGreaterEqual(week["period_index"], 75.0)
            # Small-sample model fallback: <2 formal models, so models with n>=3 are still shown with min_met=False
            self.assertEqual(week["formal_model_count"], 0)
            self.assertTrue(any(m["model"] == "gpt-6.2-sol" and not m["min_met"] for m in week["models"]))

            # 30d window only has <4 comparable 30-day windows -> insufficient_history
            month = aggregate.summary(conn, range_key="30d", labels=labels)
            self.assertIsNone(month["period_index"])
            self.assertEqual(month["period_index_mode"], "insufficient_history")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
