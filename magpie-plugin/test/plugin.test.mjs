import assert from "node:assert/strict";
import test from "node:test";

import { snapshotFrom } from "../daemon.mjs";
import { assistantTextFrom, contentText, userTextFrom } from "../hooks.mjs";

test("chat request last user message", () => {
  const body = {
    messages: [
      { role: "system", content: "rules" },
      { role: "user", content: "第一句" },
      { role: "assistant", content: "回答" },
      { role: "user", content: [{ type: "text", text: "你又搞错了" }] },
    ],
  };
  assert.equal(userTextFrom(body), "你又搞错了");
});

test("anthropic request content blocks", () => {
  const body = {
    messages: [
      { role: "user", content: "先这样" },
      { role: "user", content: [{ type: "text", text: "你读没读过 design.md？" }] },
    ],
  };
  assert.equal(userTextFrom(body), "你读没读过 design.md？");
});

test("responses and gemini request shapes", () => {
  assert.equal(
    userTextFrom({ input: [{ role: "user", content: [{ type: "input_text", text: "为什么又错了" }] }] }),
    "为什么又错了",
  );
  assert.equal(
    userTextFrom({ contents: [{ role: "user", parts: [{ text: "答非所问" }] }] }),
    "答非所问",
  );
  assert.equal(userTextFrom({ input: "纯文本输入" }), "纯文本输入");
});

test("assistant reply shapes", () => {
  assert.equal(
    assistantTextFrom({ content: [{ type: "text", text: "我改。" }] }),
    "我改。",
  );
  assert.equal(
    assistantTextFrom({ choices: [{ message: { content: "好的" } }] }),
    "好的",
  );
  assert.equal(assistantTextFrom({ output_text: "完成" }), "完成");
  assert.equal(
    assistantTextFrom({ output: [{ content: [{ type: "output_text", text: "结果" }] }] }),
    "结果",
  );
  assert.equal(
    assistantTextFrom({ candidates: [{ content: { parts: [{ text: "答案" }] } }] }),
    "答案",
  );
});

test("contentText keeps text parts only", () => {
  assert.equal(contentText([{ type: "text", text: "a" }, { type: "image" }, "b"]), "a\nb");
  assert.equal(contentText("x"), "x");
  assert.equal(contentText(null), "");
});

test("snapshot keeps the sidebar fields and hides full text", () => {
  const summary = {
    index: 82.4,
    index_mode: "percentile",
    latest_week: "2026-12-07",
    latest_week_rate: 10.7,
    baseline: 3.5,
    events: 168,
    human_messages: 3127,
    rate: 5.37,
    today_events: 14,
    last_hour_events: 1,
    sparkline: [1, 2, 3],
    models: [
      { model: "gpt-6.2-sol", rate: 10.6, messages: 635, min_met: true, source_label: "Codex", trigger: "标点" },
      { model: "b", rate: 9, messages: 62, min_met: false, source_label: "Claude Code", trigger: "返工" },
      { model: "c", rate: 8, messages: 50, min_met: true, source_label: "Codex", trigger: "质疑" },
      { model: "d", rate: 7, messages: 60, min_met: true, source_label: "Codex", trigger: "质疑" },
    ],
    latest_case: { id: "x", ts: "2026-12-12T12:00:00Z", model: "m", source_label: "Codex", score: 0.9, text: "FULL", excerpt: "片段" },
    sources: [{ label: "Codex" }, { label: "Claude Code" }],
  };
  const snapshot = snapshotFrom(summary, { last_scan: { finished_at: "2026-12-12T12:00:00Z" } });
  assert.equal(snapshot.ok, true);
  assert.equal(snapshot.index, 82);
  assert.equal(snapshot.models.length, 3);
  assert.equal(snapshot.latest_case.excerpt, "片段");
  assert.equal(snapshot.latest_case.text, undefined);
  assert.deepEqual(snapshot.sources, ["Codex", "Claude Code"]);
});
