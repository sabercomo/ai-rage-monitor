import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rage import pipeline, store
from rage.lexicon import (
    Lexicon,
    add_user_terms,
    effective_lexicon_payload,
    remove_user_terms,
    reset_user_lexicon,
    save_effective_lexicon,
    user_lexicon_summary,
)


class UserLexiconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "lexicon_user.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_term_changes_default_lexicon(self):
        self.assertFalse(Lexicon.load_default(self.path).score("你大爷").is_event)
        result = add_user_terms(self.path, ["你大爷"], "profanity")
        self.assertEqual(result["added"], ["你大爷"])
        lexicon = Lexicon.load_default(self.path)
        self.assertTrue(lexicon.version.startswith("0.3+user-"))
        scored = lexicon.score("你大爷")
        self.assertTrue(scored.is_event)
        self.assertIn("profanity", scored.categories)

    def test_regex_terms_and_remove(self):
        add_user_terms(self.path, ["[你们您]大爷"], "profanity", regex=True)
        self.assertTrue(Lexicon.load_default(self.path).score("您大爷").is_event)
        result = remove_user_terms(
            self.path, ["[你们您]大爷"], "profanity", regex=True
        )
        self.assertEqual(result["removed"], ["[你们您]大爷"])
        self.assertFalse(Lexicon.load_default(self.path).score("您大爷").is_event)

    def test_builtin_terms_are_not_duplicated_or_removed(self):
        added = add_user_terms(self.path, ["傻逼"], "profanity")
        self.assertEqual(added["added"], [])
        self.assertEqual(added["skipped"][0]["reason"], "已在内置词库")
        removed = remove_user_terms(self.path, ["傻逼"], "profanity")
        self.assertEqual(removed["removed"], [])
        self.assertEqual(removed["skipped"][0]["reason"], "内置词条不能删除")

    def test_unknown_category_and_bad_regex_are_rejected(self):
        with self.assertRaises(ValueError):
            add_user_terms(self.path, ["测试"], "not-a-category")
        with self.assertRaises(ValueError):
            add_user_terms(self.path, ["("], "profanity", regex=True)

    def test_effective_payload_round_trip_and_reset(self):
        effective = effective_lexicon_payload(self.path)
        self.assertEqual(effective["source"], "default")
        self.assertNotIn("你大爷", effective["lexicon"]["categories"]["profanity"]["terms"])

        effective["lexicon"]["categories"]["profanity"]["terms"].append("你大爷")
        saved = save_effective_lexicon(self.path, effective["lexicon"])
        self.assertEqual(saved["source"], "custom")
        self.assertIn("你大爷", saved["lexicon"]["categories"]["profanity"]["terms"])
        self.assertTrue(self.path.exists())

        reset = reset_user_lexicon(self.path)
        self.assertEqual(reset["source"], "default")
        self.assertFalse(self.path.exists())

    def test_malformed_file_is_ignored_for_scoring(self):
        self.path.write_text("{not json", encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            lexicon = Lexicon.load_default(self.path)
        self.assertEqual(lexicon.version, Lexicon.load().version)
        self.assertIn("用户词库读取失败", stderr.getvalue())


    def test_ingest_uses_user_overlay(self):
        add_user_terms(self.path, ["你大爷"], "profanity")
        db = Path(self.tmp.name) / "rage.sqlite"
        with patch.dict(os.environ, {"RAGE_LEXICON": str(self.path)}):
            result = pipeline.ingest_turn(
                db,
                {
                    "session": "user-lexicon-test",
                    "model": "test-model",
                    "user_text": "你大爷",
                    "ts": "2026-12-12T10:00:00Z",
                },
            )
        self.assertIsNotNone(result)
        self.assertTrue(result["is_event"])
        conn = store.connect(db)
        try:
            row = conn.execute(
                "SELECT lexicon_version FROM scores WHERE message_id = ?",
                (result["message_id"],),
            ).fetchone()
        finally:
            conn.close()
        self.assertTrue(row["lexicon_version"].startswith("0.3+user-"))


    def test_rescore_recomputes_existing_messages_without_clearing(self):
        db = Path(self.tmp.name) / "rage.sqlite"
        with patch.dict(os.environ, {"RAGE_LEXICON": str(self.path)}):
            first = pipeline.ingest_turn(
                db,
                {
                    "session": "rescore-test",
                    "model": "test-model",
                    "user_text": "你大爷",
                    "ts": "2026-12-12T10:00:00Z",
                },
            )
        self.assertFalse(first["is_event"])
        add_user_terms(self.path, ["你大爷"], "profanity")
        with patch.dict(os.environ, {"RAGE_LEXICON": str(self.path)}):
            result = pipeline.rescore(db)
        self.assertEqual(result["events"], 1)
        self.assertEqual(result["human_messages"], 1)
        conn = store.connect(db)
        try:
            row = conn.execute(
                "SELECT is_event, lexicon_version FROM scores WHERE message_id = ?",
                (first["message_id"],),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row["is_event"], 1)
        self.assertTrue(row["lexicon_version"].startswith("0.3+user-"))

    def test_summary_of_missing_file(self):
        summary = user_lexicon_summary(self.path)
        self.assertFalse(summary["exists"])
        self.assertEqual(summary["terms"], {})
        self.assertEqual(summary["safe_patterns"], [])


if __name__ == "__main__":
    unittest.main()
