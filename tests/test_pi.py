import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rage import pipeline
from rage.ingest import pi
from rage.mcp_server import tool_summary


STAMP = "2026-12-01T00:01:00Z"
HEADER = {"type": "session", "version": 3, "id": "pi-session", "timestamp": STAMP, "cwd": "/tmp/pi"}


def entry(ident, parent, kind="message", **data):
    return {"type": kind, "id": ident, "parentId": parent, "timestamp": STAMP, **data}


def msg(ident, parent, role, content, **data):
    return entry(ident, parent, message={"role": role, "content": content, **data})


def write(path, *rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


class PiTests(unittest.TestCase):
    def test_only_active_branch_with_visible_human_and_assistant_messages(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.jsonl"
            write(path, HEADER,
                  msg("u1", None, "user", "整理样例"),
                  msg("abandoned", "u1", "user", "弃用分支"),
                  entry("summary", "u1", "branch_summary", summary="自动总结"),
                  entry("compact", "summary", "compaction", summary="压缩摘要"),
                  msg("tool", "compact", "toolResult", "工具回执"),
                  msg("system", "tool", "system", "系统提示"),
                  entry("custom", "system", "custom_message", content="插件注入", display=True),
                  msg("a1", "custom", "assistant", [
                      {"type": "thinking", "thinking": "私有推理"},
                      {"type": "toolCall", "name": "read"},
                      {"type": "text", "text": "整理好了"},
                  ], model="test-model"),
                  msg("u2", "a1", "user", [
                      {"type": "text", "text": '<skill name="x" location="/tmp/x">技能说明</skill> 接着查'},
                      {"type": "text", "text": '<file name="/tmp/x">附件正文</file>'},
                      {"type": "image", "data": "discard"},
                  ]),
                  msg("failed", "u2", "assistant", "服务错误", stopReason="error"),
                  entry("end", "failed", "session_info", name="示例标题"))
            before = path.read_bytes()
            (conv,) = pi.iter_conversations(directory)
            self.assertEqual(conv.title, "示例标题")
            self.assertEqual([(m.message_id, m.text, m.model) for m in conv.messages], [
                ("u1", "整理样例", None), ("a1", "整理好了", "test-model"), ("u2", "接着查", None),
            ])
            self.assertEqual(path.read_bytes(), before)

    def test_fork_keeps_only_new_turns_and_does_not_open_header_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out_of_scope = root.parent / "not-in-scan-root.jsonl"
            write(root / "fork.jsonl",
                  {**HEADER, "parentSession": str(out_of_scope), "timestamp": "2026-12-02T00:00:00Z"},
                  msg("old", None, "user", "复制的旧轮次"),
                  {**msg("new", "old", "user", "独立的新轮次"), "timestamp": "2026-12-02T00:00:02Z"})
            (conv,) = pi.iter_conversations(root)
            self.assertEqual([m.message_id for m in conv.messages], ["new"])

    def test_legacy_linear_and_environment_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root / "legacy.jsonl",
                  {k: v for k, v in dict(HEADER, modelId="test", provider="test").items() if k != "version"},
                  {"type": "message", "timestamp": STAMP, "message": {"role": "user", "content": "旧版问题"}},
                  {"type": "message", "timestamp": STAMP, "message": {"role": "toolResult", "content": "工具回执"}})
            with patch.dict(os.environ, {"PI_CODING_AGENT_SESSION_DIR": str(root)}):
                self.assertEqual(pipeline.default_local_paths()["pi"], root)
            self.assertIn("pi", pipeline.DEFAULT_LOCAL_SOURCES)
            (conv,) = pi.iter_conversations(root)
            self.assertEqual([(m.role, m.text) for m in conv.messages], [("user", "旧版问题")])

    def test_incomplete_branch_does_not_block_good_files_or_prune_saved_session(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            broken = root / "a-session.jsonl"
            db = root / "rage.sqlite"
            write(broken, HEADER, msg("original", None, "user", "之前有效"))
            result = pipeline.scan(db, sources=["pi"], paths={"pi": root})
            self.assertEqual(result["total"]["conversations"], 1)
            write(broken, HEADER, msg("original", "missing", "user", "现在断链"))
            write(root / "z-good.jsonl", {**HEADER, "id": "other"}, msg("new", None, "user", "仍能扫描"))
            result = pipeline.scan(db, sources=["pi"], paths={"pi": root}, reset=True)
            self.assertEqual(result["total"]["errors"], 1)
            self.assertEqual(result["total"]["human_messages"], 2)
            with patch("rage.mcp_server._default_db_path", return_value=db):
                summary = tool_summary({"period": "all", "sources": ["pi"]})
                self.assertEqual(summary["all_sources_in_period"][0]["label"], "Pi")
                self.assertEqual(summary["human_messages"], 2)
