import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from rage import pipeline
from rage.ingest import gemini_cli, opencode


STAMP = "2026-04-20T11:10:00.000Z"
MS = 1776683400000


class GeminiCliTests(unittest.TestCase):
    def test_filters_native_parts_replays_updates_and_deduplicates_migration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            chats = root / "demo" / "chats"
            chats.mkdir(parents=True)
            header = {"sessionId": "one", "projectHash": "fixture", "kind": "main", "lastUpdated": STAMP}

            def msg(key, kind, content, **extra):
                return {"id": key, "type": kind, "content": content, "timestamp": STAMP, **extra}

            original = msg("u1", "user", [{"text": "附件展开后送给模型的内容"}],
                           displayContent=[{"text": "请看附件"}])
            (chats / "session-old.json").write_text(json.dumps(dict(header, messages=[original])))
            stream = [
                header, original,
                msg("i1", "user", "<session_context>系统注入</session_context>"),
                msg("i2", "user", "<hook_context>钩子注入</hook_context>"),
                msg("i3", "info", "通知不得计分"),
                msg("tool", "user", [{"functionResponse": {"response": {"output": "内部回执"}}},
                                     {"text": "回执文本也不计分"}]),
                msg("a1", "gemini", [{"text": "旧响应"}], model="test-gemini",
                    toolCalls=[{"result": [{"text": "工具原文"}]}]),
                {"$patch": {"updates": [{"id": "a1", "content": [
                    {"text": "隐含推理", "thought": True}, {"text": "这是结果"},
                ]}]}},
                msg("undo", "user", "撤回的用户消息"),
                {"$rewindTo": "undo"},
                msg("removed", "user", "被整理掉的旧轮次"),
                {"$patch": {"removeIds": ["removed"]}},
                msg("u2", "user", "现在的问题"),
                {"$set": {"lastUpdated": "2026-04-20T11:12:00Z"}},
            ]
            (chats / "session-new.jsonl").write_text("".join(json.dumps(r) + "\n" for r in stream))
            (chats / "session-child.json").write_text(json.dumps(dict(
                header, kind="subagent", sessionId="child", messages=[original],
            )))
            (conv,) = gemini_cli.iter_conversations(root)
            self.assertEqual([(m.message_id, m.role, m.text, m.model) for m in conv.messages], [
                ("u1", "user", "请看附件", None),
                ("a1", "assistant", "这是结果", "test-gemini"),
                ("u2", "user", "现在的问题", None),
            ])

    def test_legacy_checkpoint_in_jsonl_replaces_instead_of_appending(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "session-fixture.jsonl"
            p.write_text("\n".join(map(json.dumps, [
                {"sessionId": "one", "projectHash": "fixture"},
                {"id": "u1", "type": "user", "content": "旧问题"},
                {"$set": {"messages": [{"id": "u2", "type": "user", "content": "保留的问题"}]}},
            ])))
            (conv,) = gemini_cli.iter_conversations(p)
            self.assertEqual([(m.message_id, m.text) for m in conv.messages], [("u2", "保留的问题")])


class OpenCodeTests(unittest.TestCase):
    def test_v1_v2_filters_tools_and_injection_and_counts_migration_once(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "opencode.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    CREATE TABLE session(id, title, directory, parent_id, revert);
                    CREATE TABLE message(id, session_id, time_created, data);
                    CREATE TABLE part(id, message_id, data);
                    CREATE TABLE session_v2(id, title, directory, parent_id, revert, fork_session_id, time_created);
                    CREATE TABLE session_message(id, session_id, type, seq, time_created, data);
                    CREATE TABLE session_part(message_id, type, ordinal, data);
                    INSERT INTO session VALUES('legacy', '旧版', '/tmp/old', NULL, NULL);
                    INSERT INTO session VALUES('upgraded', '同一份历史', '/tmp/example', NULL, NULL);
                    INSERT INTO session_v2 VALUES('upgraded', '新版', '/tmp/example', NULL, NULL, NULL, 0);
                    INSERT INTO session_v2 VALUES('delegate', '子代理', '/tmp/example', 'upgraded', NULL, NULL, 0);
                    INSERT INTO session_v2 VALUES('fork', '复制会话', '/tmp/example', NULL, NULL, 'upgraded', 50);
                """)

                def v1(mid, sid, role, part, extra=None):
                    db.execute("INSERT INTO message VALUES(?,?,?,?)", (mid, sid, MS, json.dumps(
                        {"role": role, **(extra or {})},
                    )))
                    db.execute("INSERT INTO part VALUES(?,?,?)", (f"p-{mid}", mid, json.dumps(part)))

                v1("00", "legacy", "user", {"type": "text", "text": "真人旧版问题"})
                v1("01", "legacy", "user", {"type": "text", "text": "自动继续", "synthetic": True})
                v1("02", "legacy", "user", {"type": "text", "text": "禁用块", "ignored": True})
                v1("03", "legacy", "assistant", {"type": "text", "text": "压缩总结"}, {"summary": True})
                v1("04", "legacy", "assistant", {"type": "tool", "text": "工具日志"})
                v1("05", "legacy", "assistant", {"type": "text", "text": "旧版可见回答"}, {"modelID": "v1-model"})
                v1("06", "upgraded", "user", {"type": "text", "text": "不再读取的迁移副本"})

                def v2(mid, sid, role, seq, data, ms=MS):
                    db.execute("INSERT INTO session_message VALUES(?,?,?,?,?,?)",
                               (mid, sid, role, seq, ms, json.dumps(data)))

                v2("sys", "upgraded", "system", 1, {"text": "系统命令"})
                v2("syn", "upgraded", "synthetic", 2, {"text": "自动续跑"})
                v2("u1", "upgraded", "user", 3, {"text": "真人新版问题"})
                v2("a1", "upgraded", "assistant", 4, {"content": [], "model": {"id": "v2-model"}})
                v2("a2", "upgraded", "assistant", 5, {"content": [{"type": "text", "text": "内联回答"}]})
                v2("del", "delegate", "user", 1, {"text": "委派任务"})
                v2("copy", "fork", "user", 1, {"text": "被 Fork 复制的历史"}, ms=10)
                v2("own", "fork", "user", 2, {"text": "Fork 后的新问题"})
                db.executemany("INSERT INTO session_part VALUES(?,?,?,?)", [
                    ("a1", "reasoning", 0, '{"text":"不可见推理"}'),
                    ("a1", "tool", 1, '{"text":"工具日志"}'),
                    ("a1", "text", 2, '{"text":"分表可见回答"}'),
                ])
            before = path.read_bytes()
            convs = {c.source_id: c for c in opencode.iter_conversations(path)}
            self.assertEqual(set(convs), {"legacy", "upgraded", "fork"})
            self.assertEqual([m.text for m in convs["legacy"].messages], ["真人旧版问题", "旧版可见回答"])
            self.assertEqual([m.text for m in convs["upgraded"].messages], ["真人新版问题", "分表可见回答", "内联回答"])
            self.assertEqual(convs["upgraded"].messages[1].model, "v2-model")
            self.assertEqual([m.text for m in convs["fork"].messages], ["Fork 后的新问题"])
            self.assertEqual(path.read_bytes(), before)

    def test_paths_are_registered_without_reading_other_harnesses(self):
        with patch.dict("os.environ", {
            "GEMINI_CLI_HOME": "/home/gem", "XDG_DATA_HOME": "/home/xdg", "OPENCODE_DB": "override.db",
        }):
            paths = pipeline.default_local_paths()
        self.assertEqual(paths["gemini_cli"], Path("/home/gem/.gemini/tmp"))
        self.assertEqual(paths["opencode"], Path("/home/xdg/opencode/override.db"))
        self.assertTrue({"gemini_cli", "opencode"}.issubset(pipeline.DEFAULT_LOCAL_SOURCES))
