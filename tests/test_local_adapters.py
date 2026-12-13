import json
import sqlite3
import tempfile
import unittest
from base64 import b64decode
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from rage import cli, mcp_server, pipeline
from rage.ingest import deepseek_harness, qoder


class QoderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "qoder # 测试.sqlite"
        with closing(sqlite3.connect(self.source)) as db, db:
            db.executescript("""
                CREATE TABLE chat_sessions (
                    session_id TEXT PRIMARY KEY, title TEXT, cwd TEXT, model TEXT,
                    session_kind TEXT, deleted_at INTEGER
                );
                CREATE TABLE chat_session_messages (
                    session_id TEXT, message_id TEXT, role TEXT, source TEXT, status TEXT,
                    sequence INTEGER, created_at INTEGER, payload_json TEXT,
                    is_compaction_boundary INTEGER
                );
                INSERT INTO chat_sessions VALUES ('s', '测试', '/tmp/example', 'test-model', 'standard', NULL);
                INSERT INTO chat_sessions VALUES ('deleted', '删除测试', '', NULL, 'standard', 1);
            """)
            for session, seq, role, origin, status, kind, body, compaction in [
                ("s", 4, "assistant", "sdk-projection", "completed", "text", "这是答复。", 0),
                ("s", 1, "user", "host-projection", "completed", "text", "帮我查一个例子", 0),
                ("s", 2, "system", "sdk-projection", "completed", "text", "系统注入", 0),
                ("s", 3, "user", "sdk-projection", "completed", "text", "工具回执", 0),
                ("s", 5, "assistant", "sdk-projection", "interrupted", "hook", "未收到正文", 0),
                ("s", 6, "user", "host-projection", "completed", "text", "压缩后的上下文", 1),
                ("deleted", 1, "user", "host-projection", "completed", "text", "已删除的问题", 0),
            ]:
                db.execute(
                    "INSERT INTO chat_session_messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (session, f"m{seq}", role, origin, status, seq, 1780000000000 + seq * 1000,
                     json.dumps({"parts": [{"type": kind, "text": body}]}), compaction),
                )

    def test_qoder_keeps_host_input_and_visible_reply(self):
        before = self.source.read_bytes()
        (conv,) = qoder.iter_conversations(self.source)
        self.assertEqual((conv.source_id, conv.model), ("s", "test-model"))
        self.assertEqual([(m.message_id, m.role, m.text) for m in conv.messages], [
            ("m1", "user", "帮我查一个例子"), ("m4", "assistant", "这是答复。"),
        ])
        self.assertEqual(conv.messages[0].ts.timestamp(), 1780000001)
        self.assertEqual(self.source.read_bytes(), before)

    def test_default_cli_scan_and_mcp_queries_share_registered_sources(self):
        target = self.root / "rage.sqlite"
        with patch.object(pipeline, "default_local_paths", return_value={"qoder": self.source}), redirect_stdout(StringIO()) as capture:
            self.assertEqual(cli.main(["scan", "--db", str(target), "--json"]), 0)
        scan = json.loads(capture.getvalue())
        self.assertEqual(scan["sources"]["qoder"]["human_messages"], 1)
        self.assertIn("deepseek_harness", scan["sources"])

        with patch.object(mcp_server, "_default_db_path", return_value=target):
            result = mcp_server.tool_summary({"period": "all", "sources": ["qoder", "deepseek_harness"]})
            self.assertEqual(result["human_messages"], 1)
            self.assertEqual(result["all_sources_in_period"][0]["label"], "Qoder")
            result = mcp_server.tool_scan({"sources": "qoder", "qoder_db": str(self.source)})
            self.assertEqual(result["total"]["conversations"], 1)
        enum = mcp_server.TOOLS["rage_summary"]["inputSchema"]["properties"]["sources"]["items"]["enum"]
        self.assertTrue({"qoder", "deepseek_harness"}.issubset(enum))


class DeepSeekHarnessTests(unittest.TestCase):
    def test_allow_only_user_and_model_messages(self):
        def msg(ident, role, origin, text, block="text"):
            return {"id": ident, "role": role, "source": {"kind": origin, "model": "test-model"},
                    "content": [{"type": block, "text": text}]}

        user = msg("u1", "user", "user", "请找一个例子")
        records = [{"type": "session", "version": 4, "id": "s", "delegationDepth": 0}]
        for kind, data in [
            ("agent/inbox/spliced", {"inserted": [user]}),
            ("user/message", user),
            ("user/message", user),
            ("user/message", msg("instructions", "user", "agent-instructions", "注入规则")),
            ("user/message", msg("approval", "user", "user-approval", "操作确认")),
            ("tool/result", {"message": msg("tool", "user", "user", "工具结果")}),
            ("assistant/message", {"message": msg("hidden", "assistant", "model", "私有推理", "reasoning")}),
            ("assistant/message", {"message": msg("a1", "assistant", "model", "这是结果。")}),
            ("user/message", msg("u2", "user", "user", "请给第二个例子")),
        ]:
            records.append({"type": kind, "data": data, "time": 1780000000000})
        conv = deepseek_harness._parse(map(json.dumps, records))
        self.assertEqual([(m.message_id, m.text) for m in conv.messages], [
            ("u1", "请找一个例子"), ("a1", "这是结果。"), ("u2", "请给第二个例子"),
        ])
        self.assertEqual(conv.messages[1].model, "test-model")
        self.assertEqual(conv.messages[0].ts.timestamp(), 1780000000)
        records[0]["delegationDepth"] = 1
        self.assertIsNone(deepseek_harness._parse(map(json.dumps, records)))
        records[0].update(delegationDepth=0, isSeeded=True)
        self.assertIsNone(deepseek_harness._parse(map(json.dumps, records)))
        self.assertIsNone(deepseek_harness._parse([json.dumps({
            "type": "session", "version": 4, "id": "empty",
        })]))

    def test_concatenated_frames_and_truncation(self):
        frames = b64decode("KLUv/SAMYQAAZmlyc3QgZnJhbWUKKLUv/SANaQAAc2Vjb25kIGZyYW1lCg==")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / deepseek_harness.FILENAME
            path.write_bytes(frames)
            try:
                self.assertEqual(list(deepseek_harness._lines(path)), ["first frame\n", "second frame\n"])
            except ValueError as exc:
                if "需要 Python" not in str(exc):
                    raise
                self.skipTest("no optional Zstandard reader installed")
            path.write_bytes(frames[:-1])
            with self.assertRaises((EOFError, OSError, ValueError)):
                list(deepseek_harness._lines(path))
