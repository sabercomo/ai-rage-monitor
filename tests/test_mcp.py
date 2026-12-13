import json
import os
import tempfile
import unittest
from pathlib import Path

from rage import pipeline
from rage.mcp_server import RageMCPServer

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _call(server: RageMCPServer, request_id: int, name: str, arguments: dict):
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    payload = json.loads(response["result"]["content"][0]["text"])
    return response, payload


class McpServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "rage.sqlite"
        pipeline.scan(
            cls.db,
            sources=("claude_code", "codex", "claude_ai", "chatgpt"),
            paths={
                "claude_code": FIXTURES / "claude_projects",
                "codex": FIXTURES / "codex_home",
                "claude_ai": FIXTURES / "claude_ai.json",
                "chatgpt": FIXTURES / "chatgpt.json",
            },
            reset=True,
        )
        cls.previous_db = os.environ.get("RAGE_DB")
        os.environ["RAGE_DB"] = str(cls.db)
        cls.server = RageMCPServer()

    @classmethod
    def tearDownClass(cls):
        if cls.previous_db is None:
            os.environ.pop("RAGE_DB", None)
        else:
            os.environ["RAGE_DB"] = cls.previous_db
        cls.tmp.cleanup()

    def test_initialize(self):
        response = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05", "capabilities": {}},
            }
        )
        self.assertEqual(response["result"]["serverInfo"]["name"], "rage-mcp")
        self.assertIn("tools", response["result"]["capabilities"])

    def test_tools_list(self):
        response = self.server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertEqual(
            names,
            {
                "rage_summary",
                "rage_search",
                "rage_case",
                "rage_leaderboard",
                "rage_explain",
                "rage_status",
                "rage_scan",
                "rage_lexicon",
            },
        )

    def test_notification_has_no_response(self):
        self.assertIsNone(
            self.server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )

    def test_summary_counts_fixtures(self):
        _, payload = _call(self.server, 3, "rage_summary", {"period": "all"})
        self.assertEqual(payload["human_messages"], 9)
        self.assertEqual(payload["events"], 0)

    def test_summary_supports_today_custom_dates_and_sources(self):
        _, today = _call(self.server, 30, "rage_summary", {"period": "today"})
        self.assertEqual(today["range_key"], "today")
        self.assertEqual(today["series_unit"], "小时")

        _, filtered = _call(
            self.server,
            31,
            "rage_summary",
            {"period": "all", "sources": ["claude_code", "codex"]},
        )
        self.assertEqual(filtered["selected_sources"], ["claude_code", "codex"])
        self.assertEqual(filtered["human_messages"], 5)
        self.assertTrue(any(s["source"] == "claude_ai" for s in filtered["all_sources_in_period"]))

        _, custom = _call(
            self.server,
            32,
            "rage_summary",
            {"date_from": "2026-01-01", "date_to": "2026-12-31"},
        )
        self.assertEqual(custom["range_key"], "custom")
        self.assertEqual(custom["date_from"], "2026-01-01")
        self.assertEqual(custom["date_to"], "2026-12-31")

    def test_search_and_case(self):
        _, payload = _call(self.server, 4, "rage_search", {"query": "导出按钮"})
        self.assertEqual(payload["count"], 1)
        message_id = payload["results"][0]["id"]
        _, case = _call(self.server, 5, "rage_case", {"id": message_id, "context": 1})
        self.assertEqual(case["id"], message_id)
        self.assertTrue(any(item["is_focus"] for item in case["context"]))

    def test_explain(self):
        _, payload = _call(self.server, 6, "rage_search", {"query": "导出按钮"})
        message_id = payload["results"][0]["id"]
        _, explanation = _call(self.server, 7, "rage_explain", {"id": message_id})
        self.assertEqual(explanation["id"], message_id)
        self.assertIn("categories", explanation)

    def test_scan_tool(self):
        _, payload = _call(
            self.server,
            8,
            "rage_scan",
            {
                "sources": "claude_code",
                "claude_root": str(FIXTURES / "claude_projects"),
            },
        )
        self.assertEqual(payload["sources"]["claude_code"]["conversations"], 1)
        self.assertEqual(payload["sources"]["claude_code"]["human_messages"], 2)

    def test_lexicon_tool(self):
        _, payload = _call(self.server, 10, "rage_lexicon", {"action": "list"})
        self.assertIn(payload["source"], {"default", "custom"})
        self.assertIn("version", payload)

    def test_unknown_tool(self):
        response = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "nope", "arguments": {}},
            }
        )
        self.assertEqual(response["error"]["code"], -32602)


if __name__ == "__main__":
    unittest.main()
