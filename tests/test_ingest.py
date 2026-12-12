import unittest
from pathlib import Path

from rage.ingest import chatgpt, claude_ai, claude_code, codex

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class ClaudeCodeParserTests(unittest.TestCase):
    def test_filters_and_text(self):
        conv = next(claude_code.iter_conversations(FIXTURES / "claude_projects"))
        self.assertEqual(conv.title, "导出按钮修复")
        self.assertEqual(conv.model, "claude-test")
        self.assertEqual(conv.project, "/tmp/proj")
        self.assertEqual([m.role for m in conv.messages], ["user", "assistant", "user"])
        self.assertEqual(conv.messages[0].text, "帮我修一下导出按钮")
        self.assertEqual(conv.messages[1].text, "好的，我来改")
        self.assertEqual(conv.messages[2].text, "看看这个")

    def test_skips_meta_sidechain_images_and_tool_results(self):
        conv = next(claude_code.iter_conversations(FIXTURES / "claude_projects"))
        texts = [m.text for m in conv.messages]
        for dropped in ("meta text", "sidechain text", "result"):
            self.assertNotIn(dropped, texts)
        for message in conv.messages:
            self.assertNotIn("pasted_content", message.text)
            self.assertNotIn("system-reminder", message.text)


class CodexParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conv = next(codex.iter_conversations(FIXTURES / "codex_home"))

    def test_user_messages(self):
        users = [m.text for m in self.conv.messages if m.role == "user"]
        self.assertEqual(
            users,
            ["帮我看看这个 bug", "我刚才说的你改了吗", "为啥啊？？？"],
        )

    def test_skips_agents_and_developer(self):
        users = [m.text for m in self.conv.messages if m.role == "user"]
        self.assertFalse(any("AGENTS.md" in text for text in users))
        self.assertFalse(any("developer instructions" in text for text in users))

    def test_assistant_internal_lines_removed(self):
        assistant = [m.text for m in self.conv.messages if m.role == "assistant"]
        self.assertEqual(assistant, ["我来看一下 已经定位到问题"])

    def test_model_from_turn_context(self):
        self.assertEqual(self.conv.messages[0].model, "gpt-test")


class ClaudeAiParserTests(unittest.TestCase):
    def test_messages(self):
        conv = next(claude_ai.iter_conversations(FIXTURES / "claude_ai.json"))
        self.assertEqual(conv.title, "测试会话")
        self.assertEqual([m.role for m in conv.messages], ["user", "assistant", "user"])
        self.assertEqual(conv.messages[0].text, "帮我改一下")
        self.assertEqual(conv.messages[2].text, "再试试")


class ChatGptParserTests(unittest.TestCase):
    def test_current_chain(self):
        conv = next(chatgpt.iter_conversations(FIXTURES / "chatgpt.json"))
        self.assertEqual(conv.title, "ChatGPT 测试")
        self.assertEqual([m.text for m in conv.messages], ["问题", "回答", "再问"])
        self.assertEqual(conv.messages[1].model, "gpt-test")


if __name__ == "__main__":
    unittest.main()
