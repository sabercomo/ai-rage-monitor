// Magpie async gateway hooks: after a completed reply, send the user turn and
// the assistant reply to the local rage daemon. Bun hooks can use fetch;
// the synchronous middleware cannot, which is why this is a hooks plugin.
// Privacy: only requests from this computer (local / magpie-key) are kept.

import { api } from "./daemon.mjs";

const seen = new Map();
const DEDUPE_MS = 5 * 60_000;

export function contentText(content) {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) {
    if (content && typeof content === "object") return String(content.text || content.content || "");
    return "";
  }
  return content
    .map((part) => {
      if (typeof part === "string") return part;
      if (!part || typeof part !== "object") return "";
      return String(part.text || part.content || "");
    })
    .filter(Boolean)
    .join("\n");
}

export function userTextFrom(body) {
  if (!body || typeof body !== "object") return "";
  if (Array.isArray(body.messages)) {
    for (let index = body.messages.length - 1; index >= 0; index--) {
      const message = body.messages[index];
      if (message?.role === "user") return contentText(message.content).trim();
    }
  }
  if (typeof body.input === "string") return body.input.trim();
  if (Array.isArray(body.input)) {
    for (let index = body.input.length - 1; index >= 0; index--) {
      const item = body.input[index];
      if (item?.role === "user") return contentText(item.content).trim();
    }
  }
  if (Array.isArray(body.contents)) {
    for (let index = body.contents.length - 1; index >= 0; index--) {
      const item = body.contents[index];
      if (item?.role === "user") return contentText(item.parts || item.content).trim();
    }
  }
  return "";
}

export function assistantTextFrom(reply) {
  if (!reply) return "";
  if (typeof reply === "string") return reply.trim();
  if (reply.content) return contentText(reply.content).trim();
  if (Array.isArray(reply.choices)) {
    const choice = reply.choices[0] || {};
    return (contentText(choice.message?.content) || String(choice.text || "")).trim();
  }
  if (typeof reply.output_text === "string") return reply.output_text.trim();
  if (Array.isArray(reply.output)) {
    return reply.output
      .map((item) => contentText(item?.content))
      .filter(Boolean)
      .join("\n")
      .trim();
  }
  if (Array.isArray(reply.candidates)) {
    return contentText(reply.candidates[0]?.content?.parts).trim();
  }
  return "";
}

function hash(text) {
  let value = 0x811c9dc5;
  for (let index = 0; index < text.length; index++) {
    value ^= text.charCodeAt(index);
    value = Math.imul(value, 0x01000193) >>> 0;
  }
  return value.toString(16);
}

export async function onResponse(reply, ctx) {
  if (!ctx?.success) return;
  if (!["local", "magpie-key"].includes(ctx.origin)) return;
  if (ctx.kind === "subagent" && ctx.options?.includeSubagents !== true) return;
  const user = userTextFrom(ctx.request);
  const assistant = assistantTextFrom(reply);
  if (!user || !assistant) return;

  const key = hash(`${ctx.session || ""}|${user}|${assistant}`);
  const now = Date.now();
  if (seen.has(key) && now - seen.get(key) < DEDUPE_MS) return;
  seen.set(key, now);
  if (seen.size > 200) {
    for (const [oldKey, at] of seen) if (now - at > DEDUPE_MS) seen.delete(oldKey);
  }

  try {
    await api("/api/ingest", {
      method: "POST",
      timeout: 5000,
      body: {
        source: "magpie",
        user_text: user.slice(0, 20000),
        assistant_text: assistant.slice(0, 60000),
        model: ctx.model || null,
        agent: ctx.agent || null,
        protocol: ctx.protocol || null,
        session: typeof ctx.session === "string" ? ctx.session : null,
        kind: ctx.kind || null,
        ts: new Date().toISOString(),
      },
    });
  } catch (error) {
    console.error("[rage-monitor hooks]", String(error?.message || error));
  }
}
