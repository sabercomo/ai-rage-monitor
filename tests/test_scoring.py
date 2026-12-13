import unittest

from rage.lexicon import Lexicon


class ScoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lex = Lexicon.load()

    def test_safe_compounds_do_not_fire(self):
        for text in ("草莓很好吃", "这个操作没问题", "这份草稿还行", "这条路很靠谱", "垃圾回收器正常"):
            with self.subTest(text=text):
                result = self.lex.score(text)
                self.assertFalse(result.is_event, result.categories)

    def test_neutral_question_does_not_fire(self):
        result = self.lex.score("为什么这个 API 报错了，帮我看看")
        self.assertFalse(result.is_event, result.categories)

    def test_operation_typo_is_not_profanity(self):
        result = self.lex.score("请问这个导出按钮怎么操做？")
        self.assertFalse(result.is_event)
        self.assertNotIn("profanity", result.categories)

    def test_operation_typo_does_not_mute_standalone_swear(self):
        for text in ("操！", "这要怎么操做？操，又改错了！"):
            with self.subTest(text=text):
                result = self.lex.score(text)
                self.assertTrue(result.is_event)
                self.assertEqual(result.matches["profanity"], ["操"])

    def test_quoted_vocabulary_is_not_profanity(self):
        for text in (
            "引用文本：“傻逼”这个词属于哪一类？",
            '请问"傻逼"这个词是什么意思？',
            "「傻逼」这个词语怎么翻译？",
        ):
            with self.subTest(text=text):
                result = self.lex.score(text)
                self.assertFalse(result.is_event)
                self.assertNotIn("profanity", result.categories)

    def test_vocabulary_quote_does_not_mute_independent_swear(self):
        result = self.lex.score("“傻逼”这个词是什么意思？操，你又答错了！")
        self.assertTrue(result.is_event)
        self.assertEqual(result.matches["profanity"], ["操"])

    def test_quoting_an_insult_without_vocabulary_discussion_keeps_signal(self):
        result = self.lex.score("你就是个“傻逼”，又改错了！")
        self.assertTrue(result.is_event)
        self.assertIn("傻逼", result.matches["profanity"])

    def test_direct_swearing_fires(self):
        result = self.lex.score("傻逼吧，这又错了")
        self.assertTrue(result.is_event)
        self.assertIn("profanity", result.categories)
        self.assertIn("rework", result.categories)

    def test_rework_and_doubt_fires(self):
        text = "我让你改的是导出按钮，不是把整个工具栏删了。你读一遍我上一句行吗？"
        result = self.lex.score(text)
        self.assertTrue(result.is_event)
        self.assertIn("rework", result.categories)

    def test_exclamation_burst_fires(self):
        self.assertTrue(self.lex.score("！！！！").is_event)
        self.assertFalse(self.lex.score("！！").is_event)

    def test_lone_mild_signal_is_not_an_event(self):
        for text in ("算了不加，先提交", "啥？？？", "服了"):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)

    def test_despair_fires(self):
        result = self.lex.score("行，你赢了。我自己写。")
        self.assertTrue(result.is_event)
        self.assertIn("despair", result.categories)

    def test_question_burst_and_repeat_fires(self):
        result = self.lex.score("？？？ 这不就是我第一遍说的吗")
        self.assertTrue(result.is_event)
        self.assertIn("doubt", result.categories)
        self.assertIn("repeat", result.categories)

    def test_repeat_similarity_is_only_a_lead(self):
        result = self.lex.score(
            "把导出按钮改成次要样式，不要动工具栏。",
            prev_user_text="把导出按钮改成次要样式，不要动工具栏。",
        )
        self.assertFalse(result.is_event)
        self.assertIn("repeat", result.categories)

    def test_explicit_repeat_fires(self):
        result = self.lex.score(
            "我说了，把导出按钮改成次要样式，不要动工具栏。",
            prev_user_text="把导出按钮改成次要样式，不要动工具栏。",
        )
        self.assertTrue(result.is_event)
        self.assertIn("repeat", result.categories)

    def test_academic_rewrite_is_not_rework(self):
        result = self.lex.score("霍耐特权力的批判是重写黑格尔法哲学的。")
        self.assertFalse(result.is_event, result.categories)

    def test_routine_rewrite_keeps_rework_signal_without_rage(self):
        result = self.lex.score("重写一下这段，别改结构。")
        self.assertFalse(result.is_event)
        self.assertEqual(result.target, "routine")
        self.assertIn("rework", result.categories)

    def test_english_word_boundary(self):
        self.assertFalse(self.lex.score("This class documents the passage.").is_event)
        self.assertTrue(self.lex.score("This is stupid, fix it.").is_event)

    def test_reliable_and_rollback_are_not_profanity(self):
        for text in (
            "这个方案可靠性更高，回滚也容易。",
            "新增测试覆盖写入失败回滚、取消与并发替换。",
            "重新计算了汇总，结果没有变化。",
            "目前积累了 31 个样本周。",
            "主要靠开发环境路径，安装还没完成。",
        ):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)

    def test_standalone_swear_still_fires(self):
        for text in ("靠，又错了", "滚，别改了", "我靠，怎么又错了"):
            with self.subTest(text=text):
                self.assertTrue(self.lex.score(text).is_event)

    def test_explanatory_phrases_are_not_rework(self):
        for text in (
            "404 不是这个子域名坏了，是面板换了路径。",
            "请按要求生成测试数据。",
        ):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)

    def test_creative_writing_is_excluded(self):
        text = "还是重点写h部分。下一章 沈见微从后面靠上来，谢麻了。沈说闭嘴。"
        result = self.lex.score(text)
        self.assertFalse(result.is_event)
        self.assertIn("creative_writing", result.flags)

    def test_creative_blame_still_fires(self):
        result = self.lex.score("你写的下一章太差了，重写")
        self.assertTrue(result.is_event)
        self.assertNotIn("creative_writing", result.flags)

    def test_reference_wordlist_is_excluded(self):
        text = (
            "统计指标 识别示例 辱骂率 草、傻逼、司马、你妈的 无语率 服了、难绷 "
            "质疑率 你在干嘛？？？？ 返工率 重写、重新做、又错了"
        )
        result = self.lex.score(text)
        self.assertFalse(result.is_event)
        self.assertIn("quoted_profanity", result.flags)

    def test_pasted_markup_only_trusts_profanity(self):
        html = "<div><p>小说正文，角色麻了</p><span>又错了</span></div>"
        self.assertFalse(self.lex.score(html).is_event)
        html_rage = "<div><p>傻逼</p><span>又错了</span><table></table></div>"
        result = self.lex.score(html_rage)
        self.assertTrue(result.is_event)
        self.assertEqual(set(result.categories), {"profanity"})

    def test_first_pass_and_self_correction_are_not_rage(self):
        for text in (
            "这是第一遍写进去的时候出的错。",
            "我觉得我搞错逻辑了。",
            "我自己写的代码，已经重写过了。",
        ):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)

    def test_not_reading_instructions_fires(self):
        for text in (
            "你读没读过 AGENTS.md？",
            "你到底有没有读过项目规则？",
            "你读过吗？我说的是导出按钮。",
            "你没读 design.md 吧，全做错了。",
            "你根本没看 design.md。",
            "没读 DESIGN.md 就动手了？",
            "都是你都没读文件，才做成这样。",
            "你都没读文件就改了？",
            "你看没看 design.md？",
        ):
            with self.subTest(text=text):
                self.assertTrue(self.lex.score(text).is_event)

    def test_common_pressure_phrases(self):
        for text in (
            "你行不行啊，就这么点事也做不好",
            "你是故意的吧？我说了不要动工具栏。",
            "你在逗我吗，这个功能根本没做。",
            "答非所问，浪费我时间。",
            "你是不是听不懂人话？",
            "did you even read the spec?",
            "you're not listening to what I said",
        ):
            with self.subTest(text=text):
                self.assertTrue(self.lex.score(text).is_event)
        for text in ("离谱", "什么鬼", "气笑了", "你退下吧"):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)

    def test_self_reading_statement_is_not_rage(self):
        self.assertFalse(self.lex.score("我没读过这本书，先了解一下。").is_event)
        self.assertFalse(self.lex.score("我没读文件就回答了。").is_event)

    def test_second_person_mistake_still_fires(self):
        self.assertTrue(self.lex.score("你又搞错了，我说的是导出按钮。").is_event)
        self.assertTrue(self.lex.score("这是第三遍了，还是不对。").is_event)

    def test_parents_is_not_profanity(self):
        result = self.lex.score("我爸妈的态度让我很生气")
        self.assertNotIn("profanity", result.categories)

    def test_abo_marker_does_not_match_english_about(self):
        from rage.text import looks_like_creative_writing

        self.assertFalse(looks_like_creative_writing("Tell me about 第一章"))
        self.assertTrue(
            looks_like_creative_writing("abo第一章，重点写h部分，下一章继续。")
        )

    def test_assistant_signals(self):
        apology, defensive, _, _ = self.lex.assistant_signals("抱歉，我理解错了。我重新来。")
        self.assertTrue(apology)
        self.assertFalse(defensive)
        apology, defensive, _, _ = self.lex.assistant_signals("作为 AI，我无法保证，建议你咨询。")
        self.assertFalse(apology)
        self.assertTrue(defensive)

    def test_furious_insult_phrases_fire(self):
        for text in (
            "你tm 是猪",
            "？？？？？？ 而不是把明细开放给整个 Wi-Fi。你tm 是猪",
            "有什么毛病",
            "你管那么多？？？？ 自以为是，你以为我想不到？傻逼！！！！！！",
            "谁让你替我做决定！！！！！！",
        ):
            with self.subTest(text=text):
                result = self.lex.score(text)
                self.assertTrue(result.is_event, result.categories)


    def test_technical_whats_wrong_is_not_profanity(self):
        for text in ("这个接口有什么毛病", "这段代码有什么毛病，帮我看看", "我的车有什么毛病"):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)

    def test_contextual_retorts_need_support(self):
        for text in ("你管那么多", "自以为是", "你以为我想不到"):
            with self.subTest(text=text):
                self.assertFalse(self.lex.score(text).is_event)
        self.assertTrue(self.lex.score("你管那么多？？？？").is_event)

    def test_venting_flag_on_third_party_report(self):
        text = "我真是服了！！！我 Mac 上明明关了这个功能，Windows 那边又给我反向同步？？？？"
        prev = (
            "明白，你是退出 A 再关机，没在 B 上退出账号。"
            "不像是关机把 Mac 踢下线了；先不用开 Windows。"
        )
        result = self.lex.score(text, prev_assistant_text=prev)
        self.assertIn("venting", result.flags)
        self.assertFalse(result.is_event)
        baseline = self.lex.score(text)
        self.assertAlmostEqual(result.score, baseline.score)
        self.assertEqual(result.raw, baseline.raw)
        self.assertEqual(result.categories, baseline.categories)
        self.assertEqual(result.is_event, baseline.is_event)

    def test_venting_flag_ignores_ai_work_request(self):
        prev = "v0.8 已合并到 main，并发布到 GitHub。"
        for text in (
            "版本号更新啊？？？？",
            "这个 bug 不需要修？？？？",
            "这里设计不对啊。推荐不要自己复制。",
            "先修这个 bug。这能修？？？？",
        ):
            with self.subTest(text=text):
                result = self.lex.score(text, prev_assistant_text=prev)
                self.assertNotIn("venting", result.flags)

    def test_venting_flag_ignores_quote_challenge(self):
        prev = "手机端的日历同步功能已经恢复正常。"
        result = self.lex.score(
            "手机端的日历同步功能已经恢复正常？？？明明还是失败啊！",
            prev_assistant_text=prev,
        )
        self.assertNotIn("venting", result.flags)

    def test_venting_flag_ignores_ai_agency(self):
        result = self.lex.score(
            "我就说为啥给我写一堆屎山！！！！",
            prev_assistant_text="我看了 AGENTS.md，需要改的地方分三类。",
        )
        self.assertNotIn("venting", result.flags)

    def test_venting_flag_ignores_other_ai_actor(self):
        result = self.lex.score(
            "我靠 gemini 给我改的什么 UI。撤回所有 UI 改动！",
            prev_assistant_text="0.7.1 已部署，服务已重启。",
        )
        self.assertNotIn("venting", result.flags)


if __name__ == "__main__":
    unittest.main()
