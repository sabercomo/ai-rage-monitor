import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rage import aggregate, feedback, pipeline, store
from rage.lexicon import Lexicon


class AttributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lex = Lexicon.load()

    def test_one_question_signal(self):
        for text in ("？？？？", "?????", "？？？ 和 ？？？？？？", "请确认一下？？？？"):
            with self.subTest(text=text):
                result = self.lex.score(text)
                self.assertEqual(result.categories, {"doubt": 2})
                self.assertFalse(result.is_event)
        self.assertTrue(self.lex.score("你管那么多？？？？").is_event)
        self.assertTrue(self.lex.score("我说过不要改这里？？？？").is_event)

    def test_verification_and_normal_iteration(self):
        for text in ("请检查这组数字对不对？", "请再来一遍，这次用英语。",
                     "重写一下，换个语气。", "我自己弄错顺序了。", "效果太好了！！！！",
                     "哈哈哈，开个玩笑！！！！", "太棒了！！！！", "。。。。。"):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)
        for text in ("这结果不对，你再确认一下对不对。", "你没按要求写，重写一下。",
                     "你写得太差了，重新来。", "可真厉害，又把好好的按钮改坏了。"):
            with self.subTest(text=text):
                self.assertTrue(self.lex.score(text).is_event)

    def test_missed_constraints_are_not_new_requests(self):
        for text in ("你明明答应保留原稿，怎么全给覆盖了？",
                     "你把我刚才强调要保留的那段删了。", "你又漏了一条要求。"):
            with self.subTest(text=text):
                result = self.lex.score(text)
                self.assertEqual(result.target, "assistant")
                self.assertEqual(result.rework_level, 2)
                self.assertIn("rework", result.categories)
        for text in ("不要把这段删了。", "如果你把我要求保留的原文删了，还能恢复吗？",
                     "比如说「你之前写错了」，这是一个例子。"):
            self.assertFalse(self.lex.score(text).is_event)

    def test_reviewer_requires_independent_evidence(self):
        lex = Lexicon.load()
        calls = []
        lex.reviewer = lambda turn: calls.append(turn) or True
        for text in ("。。。。。", "太好了！！！！", "请再写一份", "？？？？", "如果你又改坏了该怎么办？",
                     "我手机的系统刚才崩了，真是服了！！！", "你之前提到的两条路有什么区别？",
                     "你怎么还没做？" + "说明" * 800):
            result = lex.score(text, prev_assistant_text="请先检查一下网络。")
            self.assertFalse(result.is_event)
        self.assertFalse(lex.score("你怎么还在改颜色？？？？").is_event)
        for text in ("你没生气吧？？？？", "还是没睡着怎么办？", "你还记得我吗？？？？",
                     "这个软件还是没升级，怎么办？", "我还是没理解这是什么意思，可以解释一下吗？"):
            self.assertFalse(lex.score(text, prev_assistant_text="可以先检查系统版本。").is_event)
        self.assertEqual(calls, [])
        args = {"prev_user_text": "别动颜色", "prev_assistant_text": "已经改好了"}
        result = lex.score("你怎么还在改颜色？？？？", **args)
        self.assertTrue(result.is_event)
        self.assertIn("review_repair", result.flags)
        self.assertEqual(result.confidence, "medium")
        self.assertEqual(len(calls), 1)
        lex.reviewer = lambda _: False
        self.assertFalse(lex.score("你怎么还在改颜色？？？？", **args).is_event)
        self.assertTrue(lex.score("答非所问，你根本没看。", **args).is_event)

    def test_repeated_correction_and_normal_request_are_distinct(self):
        self.assertEqual(self.lex.score("请再来一遍，换个例子。").rework_level, 1)
        self.assertEqual(self.lex.score("我说了，这还是不对。").rework_level, 3)
        self.assertEqual(self.lex.score("试试下一个。").rework_level, 0)
        self.assertEqual(self.lex.score("？？？？").confidence, "low")

    def test_venting_veto_preserves_intensity(self):
        result = self.lex.score("系统刚才又崩了，真是服了！！！", prev_assistant_text="请检查系统版本。")
        self.assertEqual(result.target, "venting")
        self.assertGreater(result.score, 0.5)
        self.assertFalse(result.is_event)
        result = self.lex.score("你刚改的功能又崩了，真是服了！！！", prev_assistant_text="我已修复。")
        self.assertTrue(result.is_event)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "test.sqlite"
        self.conn = store.connect(self.db)
        self.addCleanup(self.conn.close)

    def test_history_excludes_self_and_ties(self):
        start = datetime(2026, 1, 7, tzinfo=timezone.utc)
        for week in range(5):
            for i in range(5):
                pipeline.ingest_turn(self.db, {
                    "session": str(week), "ts": (start + timedelta(weeks=week, hours=i)).isoformat(),
                    "user_text": f"说明第{i}项", "model": "test",
                })
        data = aggregate.summary(self.conn)
        self.assertEqual((data["index_mode"], data["index"]), ("percentile", 0.0))
        for week in (1, 4):
            pipeline.ingest_turn(self.db, {
                "session": str(week), "ts": (start + timedelta(weeks=week, hours=6)).isoformat(),
                "user_text": "你根本没看！", "model": "test",
            })
        data = aggregate.summary(self.conn)
        self.assertEqual(data["index"], 75.0)

    def test_cache_is_bound_to_context_and_version(self):
        self.assertIsNone(feedback.cached_reviewer(self.conn))
        self.conn.execute("CREATE TABLE feedback_cache (version TEXT, digest TEXT, verdict INTEGER)")
        original = feedback.context("保留原稿", "已完成", "你怎么还在改颜色？？？？")
        key = feedback.digest(original)
        self.conn.execute("INSERT INTO feedback_cache VALUES ('old', ?, 1)", (key,))
        review = feedback.cached_reviewer(self.conn)
        self.assertIsNone(review(original))
        self.conn.execute("INSERT INTO feedback_cache VALUES (?, ?, 1)", (feedback.REVIEW_VERSION, key))
        self.conn.commit()
        self.assertIs(review(original), True)
        self.assertIsNone(review(feedback.context("改颜色", "已完成", original[2])))
        pipeline.ingest_turn(self.db, dict(session="a", user_text=original[0], assistant_text=original[1],
                                           model="first", ts="2026-11-12T12:00:00Z"))
        result = pipeline.ingest_turn(self.db, dict(session="a", user_text=original[2],
                                                    model="second", ts="2026-11-12T12:05:00Z"))
        self.assertTrue(result["is_event"])
        self.assertEqual(pipeline.rescore(self.db)["events"], 1)
        data = aggregate.summary(self.conn, min_model_n=1)
        self.assertEqual(data["top_cases"][0]["model"], "first")
        self.assertEqual(data["models"][0]["events"], 1)

    def test_local_worker_caches_votes_and_rejects_disagreement(self):
        from unittest.mock import patch
        from tools import calibrate_feedback as worker

        pipeline.ingest_turn(self.db, dict(session="review", user_text="保留现有样式。",
                                           assistant_text="已经完成。", ts="2026-11-12T13:00:00Z"))
        pipeline.ingest_turn(self.db, dict(session="review", user_text="你怎么还在改颜色？？？？",
                                           ts="2026-11-12T13:01:00Z"))
        validation = [(("", "", str(i)), i % 2 == 0) for i in range(240)]

        def fake_model(turn, verify):
            if turn[2].isdigit():
                return 0.95 if int(turn[2]) % 2 == 0 else 0.1
            return 0.02 if verify else 0.99

        with patch.object(worker, "public_examples", return_value=validation):
            result = worker.prepare(self.conn, fake_model, Path(), self.db)
            self.assertEqual((result["events"], result["reviewed"], result["inferences"]), (0, 1, 242))
            again = worker.prepare(self.conn, self.fail, Path(), self.db)
            self.assertEqual(again["inferences"], 0)
        self.assertEqual(pipeline.rescore(self.db)["events"], 0)
        self.assertTrue(all(len(r[0]) == 64 for r in self.conn.execute("SELECT digest FROM feedback_cache")))

    def test_calibration_never_tunes_on_holdout(self):
        from tools.calibrate_feedback import calibrate

        first = [(0.85, False), (0.95, True)] * 60
        other = [(0.85, True), (0.95, False)] * 60
        self.assertEqual(calibrate(first + first), (0.9, 120))
        self.assertEqual(calibrate(first + other), (0.9, 0))

    def test_pending_review_only_updates_candidate_and_uses_full_reply(self):
        from tools.calibrate_feedback import review_pending

        self.conn.execute("CREATE TABLE feedback_cache (version TEXT, digest TEXT, verdict INTEGER)")
        previous = "已按要求更新。" + "说明" * 2300 + "末尾核对色号。"
        first = pipeline.ingest_turn(self.db, dict(
            session="pending", user_text="保留原色。", assistant_text=previous,
            ts="2026-11-12T12:00:00Z"))
        second = pipeline.ingest_turn(self.db, dict(
            session="pending", user_text="你怎么还在改颜色？？？？",
            ts="2026-11-12T12:01:00Z"))
        self.assertEqual(second["flags"], ["review_pending"])

        def original():
            return tuple(self.conn.execute("SELECT * FROM scores WHERE message_id=?",
                                           (first["message_id"],)).fetchone())

        before = original()

        def vote(turn):
            self.assertFalse(self.conn.in_transaction)
            self.assertEqual(turn, feedback.context("保留原色。", previous, "你怎么还在改颜色？？？？"))
            with self.conn:
                self.conn.execute("INSERT INTO feedback_cache VALUES (?, ?, 1)",
                                  (feedback.REVIEW_VERSION, feedback.digest(turn)))
            return True

        self.assertEqual(review_pending(self.conn, vote), 1)
        self.assertEqual(review_pending(self.conn, self.fail), 1)
        self.assertEqual(before, original())
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM scan_runs").fetchone()[0], 0)
        self.assertEqual(pipeline.rescore(self.db)["events"], 1)

    def test_pending_review_does_not_overwrite_newer_score(self):
        from tools.calibrate_feedback import review_pending

        self.conn.execute("CREATE TABLE feedback_cache (version TEXT, digest TEXT, verdict INTEGER)")
        pipeline.ingest_turn(self.db, dict(session="stale", user_text="不要动标题。",
                                           assistant_text="已改好。", ts="2026-11-12T13:00:00Z"))
        item = pipeline.ingest_turn(self.db, dict(session="stale", user_text="你怎么还在改标题？？？？",
                                                 ts="2026-11-12T13:01:00Z"))
        self.assertEqual(item["flags"], ["review_pending"])

        def concurrent_change(_):
            with self.conn:
                self.conn.execute("UPDATE scores SET flags='[]' WHERE message_id=?", (item["message_id"],))
            return True

        self.assertEqual(review_pending(self.conn, concurrent_change), 0)
        self.assertEqual(self.conn.execute("SELECT flags FROM scores WHERE message_id=?",
                                           (item["message_id"],)).fetchone()[0], "[]")
