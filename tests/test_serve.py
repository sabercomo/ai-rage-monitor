import os
import unittest
from pathlib import Path
from unittest.mock import patch

from rage import store
from rage.cli import build_parser
from rage.server import _display_host, _resolve_token


class ServeConfigTests(unittest.TestCase):
    def test_serve_host_flag(self):
        parser = build_parser()
        args = parser.parse_args(["serve"])
        self.assertEqual(args.host, "127.0.0.1")
        args = parser.parse_args(["serve", "--host", "0.0.0.0"])
        self.assertEqual(args.host, "0.0.0.0")

    def test_rage_token_env(self):
        with patch.dict(os.environ, {"RAGE_TOKEN": "fixed-token"}, clear=False):
            self.assertEqual(_resolve_token(), "fixed-token")
            self.assertEqual(_resolve_token("explicit"), "explicit")
        self.assertTrue(_resolve_token("  "))

    def test_display_host(self):
        self.assertEqual(_display_host("0.0.0.0"), "127.0.0.1")
        self.assertEqual(_display_host("::"), "127.0.0.1")
        self.assertEqual(_display_host("127.0.0.1"), "127.0.0.1")
        self.assertEqual(_display_host("192.168.1.5"), "192.168.1.5")

    def test_rage_db_env(self):
        with patch.dict(os.environ, {"RAGE_DB": "/tmp/rage-custom.sqlite"}, clear=False):
            self.assertEqual(store.default_db_path(), Path("/tmp/rage-custom.sqlite").expanduser())

    def test_stats_time_and_multi_source_flags(self):
        parser = build_parser()
        today_args = parser.parse_args(["stats", "--today"])
        self.assertTrue(today_args.today)
        custom_args = parser.parse_args(
            ["stats", "--from", "2026-12-01", "--to", "2026-12-10", "--source", "claude_code,codex"]
        )
        self.assertEqual(custom_args.date_from, "2026-12-01")
        self.assertEqual(custom_args.date_to, "2026-12-10")
        self.assertEqual(custom_args.source, "claude_code,codex")


if __name__ == "__main__":
    unittest.main()
