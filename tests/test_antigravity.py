import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from rage.ingest import antigravity


def varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def field(number: int, wire: int, value) -> bytes:
    key = varint((number << 3) | wire)
    if wire == 0:
        return key + varint(int(value))
    return key + varint(len(value)) + value


def timestamp(seconds: int, nanos: int = 123_000_000) -> bytes:
    return field(1, 2, field(1, 0, seconds) + field(2, 0, nanos) + field(3, 0, 4))


def step_payload(text: str, metadata: bytes) -> bytes:
    return (
        field(1, 0, 14)
        + field(4, 0, 5)
        + field(5, 2, metadata)
        + field(7, 2, text.encode("utf-8"))
    )


class AntigravityParserTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        conv_dir = self.root / "conversations"
        conv_dir.mkdir()
        self.db = conv_dir / "0d6f5e1a-1111-4222-8333-944455556666.db"

        conn = sqlite3.connect(self.db)
        conn.executescript(
            """
            CREATE TABLE steps (
                idx INTEGER PRIMARY KEY,
                step_type INTEGER NOT NULL,
                step_payload BLOB,
                metadata BLOB
            );
            CREATE TABLE executor_metadata (idx INTEGER PRIMARY KEY, data BLOB);
            """
        )
        meta_1 = timestamp(1794306158, 372_954_000)
        meta_2 = timestamp(1794306210, 500_000_000)
        rows = [
            (0, 14, step_payload("0.6.8的设置这里，我就觉得没设计好。继续改。", meta_1), meta_1),
            (1, 14, step_payload("#timeout_long_running_search_command", meta_1), meta_1),
            (2, 14, step_payload("@[/Users/me/a.md] 帮我改 ai 味口播，真是唐完了", meta_1), meta_1),
            (3, 14, step_payload("？视觉效果呢？", meta_2), meta_2),
        ]
        conn.executemany(
            "INSERT INTO steps (idx, step_type, step_payload, metadata) VALUES (?, ?, ?, ?)",
            rows,
        )
        model_blob = field(1, 2, b"model\ngemini-3.5-flash-lite")
        conn.execute("INSERT INTO executor_metadata (idx, data) VALUES (0, ?)", (model_blob,))
        conn.commit()
        conn.close()

        summary = sqlite3.connect(self.root / "conversation_summaries.db")
        summary.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT)"
        )
        summary.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?)",
            (self.db.stem, "测试会话"),
        )
        summary.commit()
        summary.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_parses_user_text_timestamp_and_model(self):
        conv = next(antigravity.iter_conversations(self.root))
        self.assertEqual(conv.title, "测试会话")
        self.assertEqual(conv.model, "gemini-3.5-flash-lite")
        texts = [message.text for message in conv.messages]
        self.assertIn("0.6.8的设置这里，我就觉得没设计好。继续改。", texts)
        self.assertIn("帮我改 ai 味口播，真是唐完了", texts)
        self.assertIn("？视觉效果呢？", texts)
        self.assertNotIn("#timeout_long_running_search_command", texts)
        self.assertEqual(conv.messages[0].ts, datetime(2026, 11, 10, 10, 22, 38, 372954, tzinfo=timezone.utc))
        self.assertEqual(conv.messages[-1].ts, datetime(2026, 11, 10, 10, 23, 30, 500000, tzinfo=timezone.utc))

    def test_no_steps_returns_nothing(self):
        empty = self.root / "conversations" / "empty.db"
        conn = sqlite3.connect(empty)
        conn.execute("CREATE TABLE steps (idx INTEGER, step_type INTEGER, step_payload BLOB, metadata BLOB)")
        conn.commit()
        conn.close()
        conversations = list(antigravity.iter_conversations(self.root))
        self.assertEqual([conv.source_id for conv in conversations], [self.db.stem])


if __name__ == "__main__":
    unittest.main()
