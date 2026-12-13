import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from rage import pipeline, semantic, store


class LiveIngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "rage.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def test_turn_is_scored_and_session_keeps_context(self):
        first = pipeline.ingest_turn(
            self.db,
            {
                "session": "sess-1",
                "model": "gpt-test",
                "user_text": "傻逼，又错了",
                "assistant_text": "抱歉，我理解错了，我重新来。",
                "ts": "2026-12-12T10:00:00Z",
            },
        )
        self.assertIsNotNone(first)
        self.assertTrue(first["is_event"])
        self.assertIn("profanity", first["categories"])

        second = pipeline.ingest_turn(
            self.db,
            {
                "session": "sess-1",
                "model": "gpt-test",
                "user_text": "我说了，不要动工具栏。",
                "assistant_text": "明白，我只改导出按钮。",
                "ts": "2026-12-12T10:01:00Z",
            },
        )
        self.assertIsNotNone(second)
        conn = store.connect(self.db)
        try:
            counts = store.db_counts(conn)
            self.assertEqual(counts["human_messages"], 2)
            self.assertEqual(counts["assistant_messages"], 2)
            row = conn.execute(
                "SELECT prev_assistant_apology FROM scores WHERE message_id = ?",
                (second["message_id"],),
            ).fetchone()
            self.assertEqual(row["prev_assistant_apology"], 1)
        finally:
            conn.close()

    def test_duplicate_turn_is_not_stored_twice(self):
        payload = {
            "session": "sess-2",
            "model": "gpt-test",
            "user_text": "你又搞错了",
            "assistant_text": "我改。",
            "ts": "2026-12-12T11:00:00Z",
        }
        pipeline.ingest_turn(self.db, payload)
        pipeline.ingest_turn(self.db, payload)
        conn = store.connect(self.db)
        try:
            self.assertEqual(store.db_counts(conn)["human_messages"], 1)
        finally:
            conn.close()

    def test_long_session_preserves_first_turn_and_prior_context(self):
        first = {
            "session": "long:session",
            "user_text": "你又搞错了",
            "assistant_text": "抱歉，我重新来。",
            "ts": "2026-12-12T10:00:00Z",
        }
        original = pipeline.ingest_turn(self.db, first)
        for i in range(1, 25):
            pipeline.ingest_turn(self.db, {
                **first, "user_text": f"核对第 {i} 条", "ts": f"2026-12-12T10:{i:02d}:00Z",
            })
        self.assertEqual(pipeline.ingest_turn(self.db, first), original)
        with closing(store.connect(self.db)) as conn:
            counts = store.db_counts(conn)
            self.assertEqual((counts["human_messages"], counts["assistant_messages"]), (25, 25))
            self.assertEqual(counts["events"], 1)
            row = conn.execute("SELECT message_count, started_at, ended_at FROM conversations").fetchone()
            self.assertEqual(tuple(row), (50, "2026-12-12T10:00:00+00:00", "2026-12-12T10:24:00+00:00"))
            self.assertEqual(conn.execute("SELECT SUM(prev_assistant_apology) FROM scores").fetchone()[0], 24)

    def test_concurrent_retries_are_idempotent(self):
        store.connect(self.db).close()
        turns = [
            {"session": "same", "user_text": f"记录 {i}", "ts": "2026-12-12T10:00:00Z"}
            for i in range(8)
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda turn: pipeline.ingest_turn(self.db, turn), turns * 2))
        self.assertEqual(results[:8], results[8:])
        with closing(store.connect(self.db)) as conn:
            self.assertEqual(store.db_counts(conn)["human_messages"], 8)
            self.assertEqual(conn.execute("SELECT message_count FROM conversations").fetchone()[0], 8)

    def test_reset_prunes_only_the_selected_file_source(self):
        live = pipeline.ingest_turn(self.db, {"session": "keep", "user_text": "又错了"})
        fixtures = Path(__file__).parent / "fixtures"
        paths = {"claude_ai": fixtures / "claude_ai.json", "codex": fixtures / "codex_home"}
        pipeline.scan(self.db, sources=paths, paths=paths)
        empty = self.db.parent / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        pipeline.scan(self.db, sources=["claude_ai", "magpie"], reset=True,
                      paths={"claude_ai": empty, "magpie": empty})
        with closing(store.connect(self.db)) as conn:
            counts = store.counts_by_source(conn)
            self.assertNotIn("claude_ai", counts)
            self.assertEqual(counts["codex"]["human_messages"], 3)
            self.assertEqual(counts["magpie"]["events"], 1)
            self.assertEqual(conn.execute("SELECT is_event FROM scores WHERE message_id = ?",
                                          (live["message_id"],)).fetchone()[0], 1)
            self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())

    def test_failed_reset_keeps_existing_conversations(self):
        export = self.db.parent / "input.json"
        export.write_bytes((Path(__file__).parent / "fixtures/claude_ai.json").read_bytes())
        paths = {"claude_ai": export}
        pipeline.scan(self.db, sources=paths, paths=paths)
        export.write_text("{broken", encoding="utf-8")
        result = pipeline.scan(self.db, sources=paths, paths=paths, reset=True)
        self.assertEqual(result["total"]["errors"], 1)
        self.assertEqual(result["total"]["human_messages"], 2)

    def test_limited_reset_does_not_prune_unvisited_conversations(self):
        export = self.db.parent / "input.json"
        sample = json.loads((Path(__file__).parent / "fixtures/claude_ai.json").read_text(encoding="utf-8"))[0]
        export.write_text(json.dumps([sample, {**sample, "uuid": "other"}]), encoding="utf-8")
        paths = {"claude_ai": export}
        pipeline.scan(self.db, sources=paths, paths=paths)
        result = pipeline.scan(self.db, sources=paths, paths=paths, reset=True, max_files=1)
        self.assertEqual(result["total"]["conversations"], 2)


class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "rage.sqlite"
        pipeline.ingest_turn(
            self.db,
            {
                "session": "sess-3",
                "model": "gpt-test",
                "user_text": "导出按钮改成次要样式，不要动工具栏。",
                "assistant_text": "好的。",
                "ts": "2026-12-12T12:00:00Z",
            },
        )
        pipeline.ingest_turn(
            self.db,
            {
                "session": "sess-3",
                "model": "gpt-test",
                "user_text": "网络超时的 bug 修一下。",
                "assistant_text": "收到。",
                "ts": "2026-12-12T12:01:00Z",
            },
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_bigram_search(self):
        conn = store.connect(self.db)
        try:
            payload = semantic.search(conn, "导出按钮")
        finally:
            conn.close()
        self.assertEqual(payload["mode"], "local-bigram")
        self.assertTrue(payload["results"])
        self.assertIn("导出按钮", payload["results"][0]["excerpt"])

    def test_query_coverage_penalizes_tiny_messages(self):
        query = semantic.vectorize("动画做得太差")
        real = semantic.vectorize("这个动画做得太差，重做")
        tiny = semantic.vectorize("做②")
        self.assertGreater(semantic.coverage(query, real), semantic.coverage(query, tiny))
        self.assertFalse(
            any(token in tiny for token in semantic.cjk_bigrams(query))
        )

    def test_empty_query(self):
        conn = store.connect(self.db)
        try:
            self.assertEqual(semantic.search(conn, "")["results"], [])
        finally:
            conn.close()

    def test_events_only_precedes_limit_in_both_search_modes(self):
        event = pipeline.ingest_turn(self.db, {"user_text": "导出文件，你又错了"})
        with closing(store.connect(self.db)) as conn:
            def check(mode):
                top = semantic.search(conn, "导出按钮", limit=1)
                self.assertEqual(top["mode"], mode)
                self.assertFalse(top["results"][0]["is_event"])
                payload = semantic.search(conn, "导出按钮", events_only=True, limit=1)
                self.assertEqual(payload["mode"], mode)
                self.assertEqual([r["id"] for r in payload["results"]], [event["message_id"]])

            check("local-bigram")

            def embed(texts, config):
                return [[1, 0] if "导出按钮" in t else [1, 1] for t in texts]

            with (
                patch.object(semantic, "embedding_config", return_value={"model": "test"}),
                patch.object(semantic, "_embed", side_effect=embed),
            ):
                semantic.build_index(conn)
                check("embedding")
                pipeline.ingest_turn(self.db, {"user_text": "普通新消息"})
                filtered = semantic.search(conn, "导出按钮", events_only=True, limit=1)
                self.assertEqual(filtered["mode"], "embedding")

    def test_rescore_and_append_keep_vectors_and_unindexed_turns_searchable(self):
        with (
            closing(store.connect(self.db)) as conn,
            patch.object(semantic, "embedding_config", return_value={"model": "test"}),
            patch.object(semantic, "_embed", side_effect=lambda texts, cfg: [[1, 0]] * len(texts)),
        ):
            semantic.build_index(conn)
            pipeline.rescore(self.db)
            self.assertEqual(semantic.index_status(conn)["count"], 2)
            with patch.object(semantic, "embedding_config", return_value={"model": "other"}):
                self.assertEqual(semantic.search(conn, "导出")["mode"], "local-bigram")
            pipeline.ingest_turn(self.db, {"session": "sess-3", "user_text": "新建订单"})
            self.assertEqual(semantic.index_status(conn)["count"], 2)
            result = semantic.search(conn, "新建订单")
            self.assertEqual(result["mode"], "local-bigram")
            self.assertEqual(result["results"][0]["excerpt"], "新建订单")

    def test_remote_embedding_is_rejected_before_connecting(self):
        config = {"url": "https://example.invalid/v1/embeddings", "model": "test", "key": ""}
        with patch("http.client.HTTPSConnection") as connect:
            with self.assertRaisesRegex(RuntimeError, "仅允许本机"):
                semantic._embed(["测试"], config)
            connect.assert_not_called()

    def test_embedding_does_not_follow_redirects(self):
        config = {"url": "http://127.0.0.1/v1/embeddings", "model": "test", "key": ""}
        with patch("http.client.HTTPConnection") as client:
            conn = client.return_value
            conn.getresponse.return_value.status = 307
            with self.assertRaisesRegex(RuntimeError, "HTTP 307"):
                semantic._embed(["测试"], config)
            conn.request.assert_called_once()
            conn.close.assert_called_once()

    def test_index_without_config_explains(self):
        conn = store.connect(self.db)
        try:
            with self.assertRaises(RuntimeError):
                semantic.build_index(conn)
        finally:
            conn.close()

    def test_embedding_index_and_search(self):
        class Stub(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                vectors = []
                for index, text in enumerate(payload.get("input") or []):
                    vector = [0.0] * 16
                    for char in str(text):
                        vector[ord(char) % 16] += 1.0
                    vectors.append({"index": index, "embedding": vector})
                body = json.dumps({"data": vectors}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(
                os.environ,
                {
                    "RAGE_EMBED_URL": f"http://127.0.0.1:{server.server_address[1]}/v1/embeddings",
                    "RAGE_EMBED_MODEL": "stub",
                },
            ):
                conn = store.connect(self.db)
                try:
                    result = semantic.build_index(conn, batch=2)
                    self.assertEqual(result["indexed"], 2)
                    payload = semantic.search(conn, "导出按钮")
                finally:
                    conn.close()
            self.assertEqual(payload["mode"], "embedding")
            self.assertTrue(payload["results"])
            self.assertIn("导出按钮", payload["results"][0]["excerpt"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
