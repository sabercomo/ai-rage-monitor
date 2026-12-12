import json
import os
import tempfile
import threading
import unittest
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
