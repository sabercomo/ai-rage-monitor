/* Shared, local-only data layer for both confirmed report designs. */
(() => {
  "use strict";

  const params = new URLSearchParams(location.search);
  const token = params.get("token") || "";
  const period = params.get("period") || "90d";
  const styleParam = params.get("style");
  const root = document.documentElement;
  const compact = root.hasAttribute("data-compact");
  const mode = compact ? (styleParam === "simple" ? "simple" : "fun") : root.dataset.mode;
  root.dataset.mode = mode;
  const offline = document.documentElement.hasAttribute("data-magpie-report");
  const styleKey = offline ? "rage-magpie-mode" : "rage-mode";

  let savedMode = null;
  try {
    savedMode = localStorage.getItem(styleKey);
  } catch (_) {
    savedMode = null;
  }
  if (!styleParam && ["fun", "simple"].includes(savedMode) && savedMode !== mode) {
    location.replace(reportUrlFor(savedMode));
    if (!offline) return;
  }
  if (styleParam === "fun" || styleParam === "simple") {
    try {
      localStorage.setItem(styleKey, styleParam);
    } catch (_) {
      /* private mode */
    }
  }

  const clip = (value, limit = 160) => {
    const text = String(value || "");
    return text.length > limit ? `${text.slice(0, limit).trimEnd()}…` : text;
  };
  const esc = (value) =>
    String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  const num = (value) => Number(value || 0).toLocaleString("zh-CN");
  const one = (value) => (Number.isFinite(Number(value)) ? Number(value).toFixed(1) : "—");
  const pad = (value) => String(value).padStart(2, "0");
  // Read-only review flag from the scorer; it never changes score or event verdict.
  const VENTING_TIP =
    "更像是在向 AI 吐槽第三方（系统、账号、同步等），不是直接冲 AI。只读标记，仅作复查线索，不影响分数和破防判定。";
  const hasVenting = (flags) => Array.isArray(flags) && flags.includes("venting");

  function dateOf(value) {
    if (!value) return null;
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function shortTs(value) {
    const date = dateOf(value);
    if (!date) return "—";
    return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  function shortDate(value) {
    const date = dateOf(value);
    if (!date) return "—";
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  function rangeLabel(start, end) {
    const first = dateOf(start);
    const last = dateOf(end);
    if (!first || !last) return "尚无数据";
    const left = `${first.getFullYear()}.${pad(first.getMonth() + 1)}.${pad(first.getDate())}`;
    const rightYear = last.getFullYear() === first.getFullYear() ? "" : `${last.getFullYear()}.`;
    return `${left} — ${rightYear}${pad(last.getMonth() + 1)}.${pad(last.getDate())}`;
  }

  function archiveNo(end) {
    const date = dateOf(end) || new Date();
    return `RM-${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  function isoWeek(value) {
    const date = dateOf(value) || new Date();
    const target = new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const day = (target.getDay() + 6) % 7;
    target.setDate(target.getDate() - day + 3);
    const firstThursday = new Date(target.getFullYear(), 0, 4);
    const week =
      1 +
      Math.round(
        ((target - firstThursday) / 86400000 - 3 + ((firstThursday.getDay() + 6) % 7)) / 7
      );
    return { year: target.getFullYear(), week };
  }

  function levelFor(index) {
    if (index >= 93) {
      return {
        fun: "Ⅴ 级 · 濒临拔电 · 建议关机",
        simple: "Ⅴ 级 · 濒临拔电",
        rx: "濒临拔电",
        tone: "red",
      };
    }
    if (index >= 72) {
      return {
        fun: "Ⅳ 级 · 重度磨损 · 正在冒烟",
        simple: "Ⅳ 级 · 重度磨损",
        rx: "已红温",
        tone: "red",
      };
    }
    if (index >= 48) {
      return {
        fun: "Ⅲ 级 · 明显烦躁 · 开始流汗",
        simple: "Ⅲ 级 · 明显烦躁",
        rx: "有点上火",
        tone: "orange",
      };
    }
    if (index >= 22) {
      return {
        fun: "Ⅱ 级 · 有点上火",
        simple: "Ⅱ 级 · 有点上火",
        rx: "轻微上火",
        tone: "yellow",
      };
    }
    return { fun: "Ⅰ 级 · 平稳", simple: "Ⅰ 级 · 平稳", rx: "还算平稳", tone: "teal" };
  }

  function previousWeekRate(data) {
    const latest = data.latest_week || "";
    const earlier = (data.weekly || []).filter(
      (week) => week.week_start && week.week_start < latest && week.human_messages >= 5
    );
    if (!earlier.length) return null;
    return Number(earlier[earlier.length - 1].rate) || 0;
  }

  const CATEGORY_META = {
    profanity: { emoji: "🤬", label: "脏话 / 辱骂" },
    rework: { emoji: "🔨", label: "返工指令" },
    despair: { emoji: "😅", label: "无语 / 失望" },
    doubt: { emoji: "❓", label: "质疑 / 反问" },
    repeat: { emoji: "🔁", label: "重复 / 复读" },
    punctuation: { emoji: "📢", label: "标点 / 音量" },
  };

  function categoryMeta(key) {
    return CATEGORY_META[key] || { emoji: "•", label: key || "其他" };
  }

  function escapeRegExp(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function highlight(text, terms, markClass = "") {
    const raw = String(text || "");
    const valid = (terms || [])
      .filter((term) => typeof term === "string" && term.length >= 2)
      .sort((a, b) => b.length - a.length);
    if (!valid.length) return esc(raw);
    const pattern = new RegExp(valid.map(escapeRegExp).join("|"), "g");
    let output = "";
    let last = 0;
    let match;
    while ((match = pattern.exec(raw)) !== null) {
      output += esc(raw.slice(last, match.index));
      const className = markClass ? ` class="${markClass}"` : "";
      output += `<mark${className}>${esc(match[0])}</mark>`;
      last = match.index + match[0].length;
      if (match.index === pattern.lastIndex) pattern.lastIndex += 1;
    }
    output += esc(raw.slice(last));
    return output;
  }

  function heatColorFun(value) {
    if (!value) return "var(--heat-0, #FFF8E7)";
    if (value <= 2) return "var(--heat-1, #FFE4B5)";
    if (value <= 4) return "var(--heat-2, #FFB84D)";
    if (value <= 7) return "var(--heat-3, #FF7A2F)";
    if (value <= 10) return "var(--heat-4, #E61C24)";
    return "var(--heat-5, #8B0000)";
  }

  function heatColorSimple(value) {
    if (!value) return "var(--heat-0)";
    if (value <= 2) return "var(--heat-1)";
    if (value <= 4) return "var(--heat-2)";
    if (value <= 6) return "var(--heat-3)";
    if (value <= 8) return "var(--heat-4)";
    if (value <= 11) return "var(--heat-5)";
    return "var(--heat-6)";
  }

  const WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

  function weekdayOf(value) {
    const date = dateOf(value);
    return date ? WEEKDAYS[(date.getDay() + 6) % 7] : "—";
  }

  async function request(path, { method = "GET", query = {}, body } = {}) {
    if (offline) {
      await globalThis.magpie?.ready;
      const snapshot = globalThis.RAGE;
      if (!snapshot?.ok) throw new Error("本地报告快照暂未就绪，请刷新侧栏。");
      if (method === "GET" && path === "/api/summary") return snapshot.data;
      if (method === "GET" && path === "/api/status") return snapshot.status;
      throw new Error("请在 AI Rage Monitor 的本地报告中使用此功能。");
    }
    const url = new URL(path, location.origin);
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, value);
      }
    }
    const headers = { "X-Rage-Token": token };
    const options = { method, headers };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    const response = await fetch(url, options);
    const text = await response.text();
    let payload = {};
    try {
      payload = text ? JSON.parse(text) : {};
    } catch (_) {
      payload = { error: text };
    }
    if (!response.ok) throw new Error(payload.error || `${path} ${response.status}`);
    return payload;
  }

  async function api(path, query = {}) {
    return request(path, { query });
  }

  async function loadReport() {
    const [data, status] = await Promise.all([
      api("/api/summary", { period, top_cases: 3 }),
      api("/api/status").catch(() => null),
    ]);
    return { data, status };
  }

  function reportUrlFor(style) {
    if (offline) return style === "simple" ? "./simple.html" : "./index.html";
    const query = new URLSearchParams(location.search);
    query.set("style", style);
    return (compact ? "/compact" : "/report") + `?${query.toString()}`;
  }

  function openWidgetTarget(showCase) {
    if (offline) return;
    if (params.get("case")) showCase(params.get("case"));
    else if (params.get("view") === "leaderboard") document.getElementById("leaderboard")?.scrollIntoView();
  }

  function todayLabel() {
    const date = new Date();
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  // Both standalone skins and the offline report share this bundle. Apply
  // their common controls before the first paint, without another request.
  document.head.insertAdjacentHTML("beforeend", String.raw`<style>
    /* The anchor and the two button rectangles are shared. Tokens belong to each skin. */
    html { --bar-h: 62px; scroll-padding-top: calc(var(--bar-h) + 14px); }
    html[data-mode=fun] {
      --rm-paper: #fff;
      --rm-line: #141414;
      --rm-ink: #141414;
      --rm-muted: #56565d;
      --rm-tint: #fff8e7;
      --rm-rule: 2px solid #141414;
      --rm-strong: #e61c24;
      --rm-key: #ffd400;
      --rm-bold: 850;
      --rm-shadow: 3px 3px 0 #141414;
      --rm-head: #ffd400;
      --rm-tab: #141414;
      --rm-active: #ffd400;
      --rm-radius: 9px;
    }
    html[data-mode=simple] {
      --rm-paper: var(--bg-card);
      --rm-line: var(--border-strong);
      --rm-ink: var(--ink-primary);
      --rm-muted: var(--ink-secondary);
      --rm-tint: var(--bg-subtle);
      --rm-rule: 1px solid var(--border-strong);
      --rm-strong: var(--accent-red);
      --rm-key: var(--bg-muted);
      --rm-bold: 600;
      --rm-shadow: var(--shadow-card);
      --rm-head: var(--bg-canvas);
      --rm-tab: var(--ink-primary);
      --rm-active: var(--bg-card);
      --rm-radius: 11px;
    }
    html[data-theme=dark] { color-scheme: dark; }
    html:has(dialog[open]) { overflow: hidden; }
    body { overflow-x: clip; }
    #config { height: min(418px,calc(100dvh - 42px)); }
    [data-mode=simple] #config { padding: 2px; }
    [data-mode=simple] .skins { padding: 3px; }
    [data-mode=simple] .cf-head { padding-bottom: 17px; }
    [data-mode=simple] .cf-head .skins { box-shadow: none; }
    .rm-top { position: sticky; top: 0; z-index: 45; background: var(--rm-head); border-bottom: var(--rm-rule); }
    [data-mode=fun] .rm-top { border-bottom-width: 3px; }
    [data-mode=simple] .rm-top { border-bottom-color: var(--border-hairline); }
    .rm-bar { max-width: 1280px; margin: 0 auto; display: flex; align-items: center; gap: 16px; padding: 0 20px; min-height: 62px; }
    .rm-bar>* { flex-shrink: 0; }
    .rm-bar .nav-pills { flex: 1; min-width: 0; gap: 5px; justify-content: center; padding: 5px 1px; }
    .rm-bar .nav-pills a { font-size: 12px; padding: 5px 7px; }
    .rm-bar .brand-mini { white-space: nowrap; padding: 5px 8px; gap: 5px; font-size: 14px; }
    .rm-act,.rm-tools,.skins,.skins button,#settingsToggle,.quit,.cf-tabs button,.u-btn,.chant,.egg-duo button,#again,.g-siren,.cf-head h2 { display: flex; align-items: center; justify-content: center; gap: 6px; flex: none; white-space: nowrap; }
    .rm-act { margin-left: auto; gap: 7px; }
    .rm-act #redactToggle {
      display: flex;
      align-items: center;
      justify-content: center;
      height: 36px;
      width: 94px;
      padding: 0;
      white-space: nowrap;
      font-size: 12px;
    }
    .rm-act .comic-btn { padding: 6px 8px; min-height: 34px; box-shadow: 2px 2px var(--ink); }
    .rm-tools { gap: 10px; position: relative; }
    .rm-tools::before { content: ''; width: 1px; height: 22px; background: var(--rm-line); opacity: .55; margin-right: 3px; }
    .skins,#settingsToggle {
      height: 36px;
      color: var(--rm-ink);
      border: var(--rm-rule);
      border-radius: var(--rm-radius);
      background: var(--rm-paper);
      box-shadow: var(--rm-shadow);
    }
    .skins { width: 146px; padding: 2px; gap: 2px; justify-content: space-between; }
    .skins button,#settingsToggle {
      appearance: none;
      font-family: inherit;
      font-size: 13px;
      font-weight: var(--rm-bold);
      cursor: pointer;
      line-height: 1;
      transition: color .15s,background-color .15s;
    }
    .skins button { flex: 1; gap: 5px; border: 0; border-radius: calc(var(--rm-radius) - 4px); height: 100%; padding: 0; background: none; }
    .skins button:hover,#settingsToggle:hover,.quit:hover { background: var(--rm-tint); }
    .skins button[aria-pressed=true] { color: var(--rm-active); background: var(--rm-tab); }
    #settingsToggle { width: 78px; padding: 0; }
    .rm-tools svg,.rm-dialog svg:not(.guard-art) { display: block; flex-shrink: 0; }
    .rm-bar button:focus-visible,.rm-dialog button:focus-visible,.rm-dialog input:focus-visible,.rm-dialog select:focus-visible,.rm-dialog textarea:focus-visible { outline: 3px solid var(--rm-strong); outline-offset: 2px; }
    .rm-dialog {
      margin: auto;
      box-sizing: border-box;
      isolation: isolate;
      font-family: inherit;
      color: var(--rm-ink);
      padding: 0;
      max-width: calc(100vw - 28px);
      max-height: calc(100dvh - 42px);
      width: 550px;
      background: var(--rm-paper);
      border: var(--rm-rule);
      border-radius: 18px;
      box-shadow: var(--shadow-float);
      overflow: auto;
      overscroll-behavior: contain;
      line-height: 1.5;
    }
    .rm-dialog[open] { animation: rm-in .2s cubic-bezier(.2,.85,.22,1); }
    .rm-dialog::backdrop { background: rgba(16,17,19,.46); backdrop-filter: blur(3px); }
    [data-mode=fun] .rm-dialog { border-width: 3px; box-shadow: 7px 7px 0 #141414; }
    [data-mode=fun] .rm-dialog::backdrop { background: rgba(20,20,20,.58); backdrop-filter: blur(1.5px); }
    .rm-dialog :is(button,input,textarea,select) { font-family: inherit; color: inherit; }
    .rm-dialog button { cursor: pointer; }
    .rm-dialog button:disabled { opacity: .4; cursor: default; }
    .cf-head,.g-head {
      display: flex;
      align-items: center;
      gap: 18px;
      padding: 16px 22px;
      border-bottom: var(--rm-rule);
      background: var(--rm-paper);
    }
    [data-mode=fun] .cf-head { background: var(--yellow); }
    .cf-head h2 { font-size: 19px; line-height: 1.4; gap: 9px; font-weight: var(--rm-bold); margin: 0 auto 0 0; }
    .quit { height: 32px; width: 32px; border-radius: 9px; background: var(--rm-paper); border: var(--rm-rule); padding: 0; }
    [data-mode=fun] .quit { box-shadow: 2px 2px 0 #141414; }
    .cf-body { padding: 0 24px 22px; }
    .cf-tabs { display: flex; gap: 24px; border-bottom: 1px solid var(--rm-line); margin-bottom: 18px; }
    .cf-tabs button {
      margin: 0 0 -1px;
      background: none;
      padding: 17px 2px 13px;
      border: 0;
      border-bottom: 3px solid transparent;
      font-weight: var(--rm-bold);
      font-size: 14px;
      color: var(--rm-muted);
    }
    .cf-tabs button[aria-selected=true] { border-color: var(--rm-strong); color: var(--rm-strong); }
    .cf-tabs button:hover { color: var(--rm-ink); }
    .cf-body [role=tabpanel] { min-height: 220px; }
    .cf-body label { font-size: 14px; font-weight: var(--rm-bold); display: block; }
    .newword,.lab-box { display: flex; align-items: center; gap: 9px; margin-top: 9px; }
    .cf-body input,.cf-body textarea,.cf-body select {
      border: var(--rm-rule);
      background: var(--rm-paper);
      border-radius: var(--rm-radius);
      font-size: 14px;
      line-height: 1.5;
      padding: 9px 11px;
      height: 42px;
      min-width: 0;
    }
    .cf-body input { width: 0; flex: 1; }
    .cf-body select { background-color: var(--rm-tint); max-width: 150px; }
    .cf-body textarea { width: 100%; resize: vertical; min-height: 74px; }
    .cf-body .lab-box { position: relative; }
    .lab-box textarea { padding-right: 106px; }
    .lab-box .u-btn { position: absolute; right: 10px; bottom: 11px; height: 34px; padding: 0 12px; }
    .u-btn {
      padding: 0 14px;
      height: 40px;
      background: var(--rm-paper);
      border: var(--rm-rule);
      font-size: 13px;
      font-weight: var(--rm-bold);
      border-radius: var(--rm-radius);
      box-shadow: var(--rm-shadow);
    }
    .rm-dialog .primary { background: var(--rm-tab); color: var(--rm-active); }
    [data-mode=fun] .rm-dialog .primary { background: var(--yellow); color: #141414; }
    .cf-body .u-btn:hover { filter: brightness(.94); }
    .wordtitle,.cf-foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .wordtitle { margin: 20px 0 8px; }
    .wordtitle button,#wordtotal,.examples { font-size: 12px; color: var(--rm-muted); font-weight: 500; }
    .wordtitle button { background: none; padding: 0; border: 0; }
    #mine,#reading {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      padding: 13px;
      background: var(--rm-tint);
      border-radius: var(--rm-radius);
      font-size: 13px;
      color: var(--rm-muted);
    }
    #mine { min-height: 56px; }
    [data-mode=fun] :is(#mine,#reading) { border: 1.5px dashed var(--rm-line); }
    #mine button,.examples button {
      background: var(--rm-paper);
      padding: 4px 8px;
      border: var(--rm-rule);
      border-radius: 7px;
      color: var(--rm-ink);
      font-size: 12px;
    }
    #mine button { max-width: 100%; overflow-wrap: anywhere; }
    #mine button:hover,#defaults:enabled:hover { color: var(--rm-strong); }
    .cf-foot { margin-top: 17px; }
    .cf-foot > div { font-size: 12px; }
    #wordNote { color: var(--rm-muted); font-size: 12px; }
    .examples { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 12px 0 17px; }
    .examples button { font-weight: var(--rm-bold); line-height: 1.4; }
    .examples span { margin-right: 3px; }
    .examples button:hover { background: var(--rm-key); }
    #reading { min-height: 73px; gap: 14px; position: relative; }
    #reading>strong {
      font-size: 32px;
      line-height: 1;
      letter-spacing: -.03em;
      color: var(--rm-ink);
      font-family: "DIN Alternate",system-ui,sans-serif;
    }
    #reading.hot>strong { color: var(--rm-strong); }
    #reading>div:not(.concert) { min-width: 80px; flex: 1; overflow-wrap: anywhere; }
    #reading b { color: var(--rm-ink); font-weight: var(--rm-bold); }
    #reading small { display: block; font-size: 12px; margin-top: 2px; }
    #reading .sing-again {
      background: var(--yellow);
      color: #141414;
      border: var(--rm-rule);
      border-radius: 8px;
      padding: 6px 9px;
      font-size: 12px;
      font-weight: 800;
    }
    @keyframes rm-in {
      from { opacity: 0; transform: translateY(8px) scale(.985); }
    }
    @media(min-width:1211px) and (max-width:1279px) {
      .rm-bar { gap: 11px; padding: 0 14px; }
      .rm-bar .nav-pills { gap: 3px; }
      .rm-bar .nav-pills a { padding-inline: 5px; }
      .rm-act .comic-btn { padding-inline: 6px; }
    }
    @media(max-width:1210px) {
      .rm-bar { flex-wrap: wrap; row-gap: 0; min-height: 0; }
      .rm-bar .nav-pills { order: 5; flex: 0 0 100%; justify-content: flex-start; gap: 7px; max-width: 100%; padding: 0 2px 11px; }
      .rm-bar .rm-tools { height: 62px; }
      .rm-tools::before { display: none; }
      html[data-mode=fun] { --bar-h: 105px; }
    }
    @media(max-width:740px) {
      html[data-mode=fun],html[data-mode=simple] { --bar-h: 58px; }
      .rm-bar { gap: 6px; padding: 0 14px; flex-wrap: nowrap; height: 58px; }
      .rm-bar .rm-tools { height: auto; margin-left: auto; gap: 8px; }
      .rm-tools .skins,.cf-head .skins { width: 130px; }
      .rm-tools #settingsToggle { width: 68px; }
      .rm-tools .skins button,.cf-head .skins button { font-size: 12px; gap: 3px; }
      .rm-tools .skins svg,.cf-head .skins svg { width: 14px; }
      .rm-bar .brand-mini { border: 0; background: none; box-shadow: none; padding: 0; gap: 4px; font-size: 13px; }
      .rm-bar>div:first-child { gap: 6px; }
      .rm-bar>div:first-child .text-sm { font-size: 12px; }
      .rm-bar>div:first-child .text-\[11px\] { display: none; }
      .rm-bar>div:first-child .w-10 { width: 28px; height: 30px; background: transparent; box-shadow: none; border: 0; }
      .rm-sub {
        display: flex;
        align-items: center;
        justify-content: center;
        flex-wrap: wrap;
        gap: 9px;
        padding: 9px 14px 11px;
        background: var(--rm-head);
        border-bottom: var(--rm-rule);
      }
      .rm-sub .nav-pills { width: 100%; padding: 2px 1px; order: 1; }
      .rm-sub .rm-act { margin: 0 0 0 auto; gap: 9px; }
      [data-mode=simple] .rm-sub { justify-content: flex-end; padding: 11px 14px 3px; border: none; }
      .rm-sub .rm-act .comic-btn { padding: 4px 8px; }
      .cf-body { padding: 0 15px 18px; }
      #config { height: min(482px,calc(100dvh - 42px)); }
      [data-mode=simple] .cf-head { padding-bottom: 14px; }
      .cf-head { padding: 13px 15px; gap: 11px; }
      .cf-head h2 { font-size: 17px; gap: 6px; }
      .cf-tabs { gap: 20px; }
      .cf-tabs button { font-size: 13px; }
      .examples { gap: 6px; }
      .examples>span { display: none; }
      .newword { display: grid; grid-template-columns: minmax(0,1fr) auto; }
      .newword select { grid-column: 1 / -1; width: 100%; max-width: none; }
      .newword input { width: 100%; }
      .cf-body label { font-size: 13px; }
      .cf-body textarea { min-height: 100px; padding-right: 10px; padding-bottom: 47px; }
      #reading { gap: 10px; padding: 11px; }
      .cf-body textarea,.cf-body input { font-size: 16px; }
      .rm-dialog { max-width: calc(100vw - 28px); }
    }
    @media(max-width:382px) {
      .rm-bar { padding: 0 10px; }
      .rm-bar .brand-mini>span:first-child,.rm-bar>div:first-child .w-10 { display: none; }
      .rm-bar>div:first-child .text-sm,.rm-bar .brand-mini { font-size: 12px; }
      .rm-bar .rm-tools .skins { width: 112px; }
      .rm-tools .skins svg,.cf-head h2 svg { display: none; }
    }
    @media(max-width:340px) {
      .rm-tools .skins { width: 96px!important; }
      .rm-tools #settingsToggle { width: 60px; }
      .rm-bar .brand-mini,.rm-bar>div:first-child .text-sm { font-size: 11px; }
      .cf-head { gap: 7px; padding-inline: 10px; }
    }
    #trendChart>svg,#trendChartContainer>svg { max-width: 100%; }
    #wordNote.is-error { color: var(--rm-strong); }
    #advancedToggle {
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      border: 0;
      background: none;
      padding: 0;
      color: var(--rm-muted);
      text-decoration: underline;
      text-underline-offset: 3px;
    }
    #lexiconEditor { width: 100%; height: 132px; padding: 9px; resize: vertical; font: 12px/1.5 Menlo,Consolas,monospace; }
    #advanced .editor-actions { display: flex; align-items: center; gap: 10px; margin-top: 6px; }
    #advanced .u-btn { height: 33px; }
    #mine { max-height: 126px; overflow: auto; }
    @media(prefers-reduced-motion:reduce) {
      .rm-dialog[open] { animation: none; }
    }

    [data-theme="dark"] {
      --bg-canvas: #0B0D11;
      --bg-card: #13161C;
      --bg-subtle: #181C24;
      --bg-muted: #202530;
      --bg-topbar: rgba(11, 13, 17, 0.88);
      --border-hairline: rgba(255, 255, 255, 0.08);
      --border-strong: rgba(255, 255, 255, 0.16);
      --ink-primary: #F3F4F6;
      --ink-secondary: #9CA3AF;
      --ink-tertiary: #6B7280;
      --accent-red: #F43F5E;
      --accent-rose: #FB7185;
      --accent-red-soft: rgba(244, 63, 94, 0.12);
      --accent-red-tint: rgba(244, 63, 94, 0.22);
      --accent-red-border: rgba(244, 63, 94, 0.35);
      --accent-teal: #2DD4BF;
      --accent-teal-soft: rgba(45, 212, 191, 0.12);
      --accent-yellow: rgba(250, 204, 21, 0.16);
      --shadow-card: 0 1px 2px rgba(0, 0, 0, 0.3), 0 12px 28px -12px rgba(0, 0, 0, 0.5);
      --shadow-float: 0 16px 40px -8px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255, 255, 255, 0.08);
      --tooltip-bg: rgba(24, 28, 36, 0.96);
      --tooltip-ink: #F9FAFB;
      --mark-bg: linear-gradient(transparent 58%, rgba(244, 63, 94, 0.34) 58%);
      --heat-0: #1A1E26;
      --heat-1: #3B1822;
      --heat-2: #5C1D2D;
      --heat-3: #882339;
      --heat-4: #BE2846;
      --heat-5: #E11D48;
      --heat-6: #FB7185;
      --card-radius: 20px;
      --card-border-width: 1px;
      --card-border-color: var(--border-hairline);
    }

    /* Day/night and presentation style are independent. */
    html { color-scheme: light; }
    html[data-theme=dark] { color-scheme: dark; }
    [data-theme=light] .ray,[data-theme=dark] .crescent { display: none!important; }
    .theme-icon {
      display: inline-flex;
      justify-content: center;
      align-items: center;
      flex: none;
      width: 34px;
      height: 34px;
      padding: 0;
      border: var(--rm-rule);
      border-radius: var(--rm-radius);
      background: var(--rm-paper);
      color: var(--rm-ink);
      box-shadow: var(--rm-shadow);
      cursor: pointer;
    }
    .theme-icon:hover { background: var(--rm-tint); }
    .theme-icon svg { width: 17px; height: 17px; display: block; }
    [data-mode=fun] .rm-bar .nav-pills a { padding-inline: 4.8px; }
    [data-mode=fun] .rm-bar .nav-pills { gap: 4px; }
    @media(max-width:1210px) {
      [data-mode=fun] .rm-bar .nav-pills a { padding-inline: 7px; }
    }
    @media(min-width:741px) and (max-width:790px) {
      [data-mode=fun] .rm-bar { gap: 8px; padding: 0 12px; }
      [data-mode=fun] .rm-act .comic-btn { padding-inline: 5px; }
    }
    @media(max-width:360px) {
      .rm-sub .rm-act { gap: 5px; }
      .rm-sub .rm-act .comic-btn { padding: 3px 4px; font-size: 11px; }
      .rm-sub .rm-act #redactToggle { width: 76px; }
    }
    #config { height: min(496px,calc(100dvh - 36px)); }
    @media(max-width:740px) {
      #config { height: min(548px,calc(100dvh - 36px)); }
    }
    .tone-row {
      display: flex;
      gap: 10px;
      align-items: center;
      padding: 17px 0;
      border-bottom: 1px solid var(--rm-line);
      color: var(--rm-ink);
    }
    .tone-row .tone-title { font-size: 14px; font-weight: var(--rm-bold); margin-right: auto; }
    .tone-row .auto-switch {
      appearance: none;
      width: 38px;
      height: 22px;
      border: var(--rm-rule);
      border-radius: 50px;
      background: var(--rm-key);
      position: relative;
      cursor: pointer;
      padding: 0;
      flex: none;
    }
    .tone-row .auto-switch:before {
      display: block;
      content: "";
      position: absolute;
      left: 3px;
      top: 50%;
      transform: translateY(-50%);
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: var(--rm-muted);
      transition: transform 140ms ease-out;
    }
    .tone-row .auto-switch[aria-checked=true] { background: var(--rm-tab); }
    .tone-row .auto-switch[aria-checked=true]:before { transform: translate(15px,-50%); background: var(--rm-active); }
    .tone-row label { font-size: 13px; cursor: pointer; }

    .host-tones.skins { width: 268px; display: grid; grid-template-columns: 1fr 1fr 1.65fr; }
    .host-tones.skins button { display: flex; gap: 5px; }
    .host-tones.skins svg { width: 16px; height: 16px; }
    .host-tones.skins button span { margin-left: -2px; }
    @media(max-width:520px) {
      .host-tones.skins { width: 211px; grid-template-columns: repeat(3,1fr); }
      .host-tones.skins button { font-size: 12px; }
      .host-tones.skins button span { display: none; }
    }
    @media(prefers-reduced-motion:reduce) {
      * { animation: none!important; transition: none!important; scroll-behavior: auto!important; }
    }
    /* Adapt the comic inks to the same palette. */
    html[data-theme=dark] {
      --rm-paper: var(--bg-card);
      --rm-ink: var(--ink-primary);
      --rm-muted: var(--ink-secondary);
      --rm-head: var(--bg-topbar);
      --rm-line: var(--border-strong);
      --rm-tint: var(--bg-subtle);
      --rm-key: var(--bg-muted);
      --rm-strong: var(--accent-red);
    }
    html[data-theme=dark][data-mode="fun"] {
      --bg: var(--bg-canvas);
      --card: var(--bg-card);
      --card-yellow: var(--accent-yellow);
      --card-red: var(--accent-red-soft);
      --ink: var(--ink-primary);
      --ink-2: var(--ink-secondary);
      --ink-3: var(--ink-tertiary);
      --red: var(--accent-red);
      --teal: var(--accent-teal);
      --orange: var(--accent-rose);
      --yellow: #ffd400;
      --border: 3px solid black;
      --border-thin: 2px solid black;
      --shadow: 6px 6px 0 black;
      --shadow-sm: 4px 4px 0 black;
      --rm-rule: 2px solid black;
      --rm-tab: var(--yellow);
      --rm-active: #141414;
      --rm-shadow: 3px 3px 0 black;
    }
    html[data-theme=dark][data-mode=fun] body { background-color: var(--bg); background-image: radial-gradient(var(--border-hairline) 1px,transparent 1px); }
    [data-theme=dark][data-mode=fun] :is(.card,.kpi-card,.case-card,.rage-bean-btn) { box-shadow: var(--shadow),inset 0 0 0 1px var(--border-hairline); }
    [data-theme=dark][data-mode=fun] :is(.brand-mini,.nav-pills a,.comic-btn,.meta-box,.finding-item,.method-box,.quit,.modal-box,.chat-bubble,.g-actions button,.egg-duo button) { box-shadow: 3px 3px 0 black; border-color: black; }
    [data-theme=dark][data-mode=fun] :is(.comic-btn,.nav-pills a,.ctrl,.egg-duo #scold,.g-actions #again) { background: var(--bg-muted); color: var(--ink); }
    [data-theme=dark][data-mode=fun] :is(.sticker,.peak-banner,.redact-banner) { border-color: black; box-shadow: 2px 2px 0 black; }
    [data-theme=dark][data-mode=fun] :is(.sticker:not(.sticker-red,.sticker-dark),.redact-banner,.rank-badge,.data-table th,.modal-head,.censor-tape span,.modal-head .modal-sub,.rm-dialog .primary) { color: #141414; }
    [data-theme=dark][data-mode=fun] :is(.sticker-dark,.rx-prescription,.board-head,.danmaku-bar,.comic-tooltip) { background: var(--bg-canvas); color: var(--yellow); }
    [data-theme=dark][data-mode=fun] :is(.brand-mini,.comic-btn[aria-pressed=true]:not(.btn-red),.comic-btn:hover:not(.btn-red),.nav-pills a:hover,#scold:hover,#again:hover) { background: var(--yellow); color: #141414; }
    [data-theme=dark][data-mode=fun] :is(.nav-pills a.active,.sticker-red,.chant,.is-top .rank-badge,.finding-no,.rage-bean-hint,.rx-prescription b,.comic-btn.btn-red[aria-pressed=true],.danmaku-pill) { background: var(--accent-red); color: white; }
    [data-theme=dark][data-mode=fun] :is(.g-head,.cf-head) { background: var(--bg-muted); color: var(--ink); }
    [data-theme=dark][data-mode=fun] .score-num { text-shadow: 5px 5px 0 black; }
    [data-theme=dark][data-mode=fun] .stamp-box { box-shadow: 4px 4px 0 var(--accent-red-border); }
    [data-theme=dark][data-mode=fun] :is(.ci-bar,.ci-whisker,.ci-dot,.board-row,.comp-track,.gauge-track,.gauge-fill,.heat-cell,.finding-no,.rage-bean-hint,.open-case-btn) { border-color: black; }
    [data-theme=dark][data-mode=fun] :is(.chart-foot,.rx-header,.case-context,.method-box,.site-footer,.data-table th,.data-table td) { border-color: var(--border-strong); }
    [data-theme=dark][data-mode=fun] :is(.meta-box,.gauge-box,.chart-box,.method-box) { background: var(--bg-subtle); }
    [data-theme=dark][data-mode=fun] .case-quote mark { color: #141414; }
    [data-theme=dark][data-mode=fun] .board-row.is-top { background: var(--accent-red-soft); }
    [data-theme=dark][data-mode=fun] #trendChart text { fill: var(--ink-2); }
    [data-theme=dark][data-mode=fun] #trendChart text[font-size="10"][fill="#141414"] { fill: #141414; }
    [data-theme=dark][data-mode=fun] #trendChart line { stroke: var(--border-strong); }
    [data-theme=dark][data-mode=fun] .data-table td { color: var(--ink)!important; }
    [data-theme=dark][data-mode=fun] .g-script h2 { color: var(--ink); text-shadow: 3px 3px 0 var(--accent-red-tint); }
    [data-theme=dark][data-mode=fun] .g-body {
      background-color: var(--bg-card);
      background-image: radial-gradient(var(--border-hairline) 1px,transparent 1px);
    }
    [data-theme=dark][data-mode=fun] .g-script p { background: var(--card); box-shadow: 0 0 10px 4px var(--card); }
    [data-theme=dark][data-mode=fun] :is(#guard,#config) { border-color: black; box-shadow: 7px 7px 0 black; }
    [data-theme=dark][data-mode=fun] .gauge-fill { background: linear-gradient(90deg,var(--yellow),var(--accent-rose),var(--accent-red)); }
    [data-theme=dark][data-mode=fun] #reading .sing-again { color: #141414; }
    [data-theme=dark][data-mode=fun] .delta-down { background: var(--accent-teal-soft); color: var(--accent-teal); }
    [data-theme=dark][data-mode=fun] .rm-bar .nav-pills a.active,[data-theme=dark][data-mode=fun] .rm-sub .nav-pills a.active { background: var(--accent-red); color: white; }

    @media(min-width:1211px) and (max-width:1279px) {
      [data-mode=fun] .rm-bar .nav-pills a { padding-inline: 3px; }
    }

    @media(min-width:1211px) and (max-width:1279px) {
      [data-mode=fun] .rm-bar { gap: 8px; }
    }
  </style>`);

  // Style (comic/editorial) and appearance (light/dark/follow) are independent.
  // Magpie frames cannot assume access to localStorage or to the parent DOM.
  const systemTheme = matchMedia("(prefers-color-scheme: dark)");
  const themeKey = offline ? "rage-magpie-theme" : "rage-theme";
  const fallback = offline ? "auto" : "light";
  const validTone = (value) => ["light", "dark", "auto"].includes(value);
  let appearance = !offline && validTone(window.rageAppearance) ? window.rageAppearance : fallback;
  try {
    const saved = localStorage.getItem(themeKey);
    if (validTone(saved)) appearance = saved;
  } catch (_) { /* sandboxed frame */ }

  function renderAppearance() {
    const followsDark = offline ? globalThis.magpie?.theme?.dark : systemTheme.matches;
    const dark = appearance === "auto" ? (followsDark ?? systemTheme.matches) : appearance === "dark";
    const theme = dark ? "dark" : "light";
    const changed = root.dataset.theme !== theme;
    root.dataset.theme = theme;
    root.style.colorScheme = theme;
    if (compact) root.dataset.variant = mode === "fun" ? "comic" : "editorial-" + theme;
    for (const button of document.querySelectorAll(".theme-icon")) {
      button.title = dark ? "切换至浅色" : "切换至深色";
      button.setAttribute("aria-label", button.title);
    }
    if (offline) {
      document.querySelectorAll("[data-appearance]").forEach((button) => {
        button.setAttribute("aria-pressed", String(button.dataset.appearance === appearance));
      });
    } else {
      document.getElementById("auto")?.setAttribute("aria-checked", String(appearance === "auto"));
      const title = document.querySelector(".tone-title");
      if (title) title.textContent = dark ? "外观 · 深色" : "外观 · 浅色";
    }
    if (changed) document.dispatchEvent(new Event("rage-theme-change"));
  }

  let saving = Promise.resolve();
  function selectAppearance(value) {
    appearance = value;
    renderAppearance();
    try { localStorage.setItem(themeKey, value); } catch (_) { /* sandboxed frame */ }
    if (offline) {
      // Preserve unrelated plugin settings (e.g. snapshot interval).
      const options = globalThis.magpie?.options;
      if (options) {
        saving = saving.then(async () => {
          const previous = await options.get();
          await options.set({ ...previous, rageAppearance: value });
        }).catch(() => {
          document.getElementById("wordNote").textContent = "外观仅在本次打开时生效，未能保存至 Magpie。";
        });
      }
    } else {
      window.webkit?.messageHandlers?.rage?.postMessage({ action: "appearance", value });
    }
  }

  function initAppearance(config) {
    const quick = document.querySelector(".theme-icon");
    const row = config.querySelector(".tone-row");
    if (offline) {
      row.innerHTML = "<span class=\"tone-title\">外观</span><div role=\"group\" class=\"skins host-tones\" aria-label=\"插件外观\"><button type=\"button\" data-appearance=\"light\">浅色</button><button type=\"button\" data-appearance=\"dark\">深色</button><button type=\"button\" data-appearance=\"auto\" title=\"跟随 Magpie\"><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.8\" stroke-linejoin=\"round\" stroke-linecap=\"round\"><rect x=\"2\" y=\"3\" width=\"20\" height=\"14\" rx=\"2\"/><path d=\"M12 17v4m-4 0h8\"/></svg>跟随<span>Magpie</span></button></div>";
      for (const [name, icon] of [["light", ".ray"], ["dark", ".crescent"]]) {
        const copy = quick.querySelector(icon).cloneNode(true);
        copy.removeAttribute("class");
        row.querySelector('[data-appearance="' + name + '"]').prepend(copy);
      }
      row.querySelectorAll("[data-appearance]").forEach((button) => {
        button.onclick = () => selectAppearance(button.dataset.appearance);
      });
      const host = globalThis.magpie;
      host?.onTheme?.(renderAppearance);
      const initialSave = saving;
      host?.ready?.then(async () => {
        renderAppearance();
        const saved = await host.options?.get();
        if (initialSave === saving && validTone(saved?.rageAppearance)) {
          appearance = saved.rageAppearance;
          renderAppearance();
        }
      }).catch(() => { /* keep current selection if host options are unavailable */ });
    } else {
      row.prepend(quick.cloneNode(true));
      document.getElementById("auto").onclick = () => selectAppearance(
        appearance === "auto" ? root.dataset.theme : "auto"
      );
    }
    for (const button of document.querySelectorAll(".theme-icon")) {
      button.onclick = () => selectAppearance(root.dataset.theme === "dark" ? "light" : "dark");
    }
    systemTheme.addEventListener("change", renderAppearance);
    window.addEventListener("storage", (event) => {
      if (event.key === themeKey && validTone(event.newValue)) {
        appearance = event.newValue;
        renderAppearance();
      }
    });
    renderAppearance();
  }

  renderAppearance();

  function element(tag, text, className = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    return node;
  }

  // Only the skin switch and settings stay pinned on a phone. Move the actual
  // controls rather than maintaining duplicate listeners or toggle states.
  function alignReportToolbar() {
    const bar = document.querySelector(".rm-bar");
    const actions = bar.querySelector(".rm-act");
    const nav = bar.querySelector(".nav-pills");
    const tools = bar.querySelector(".rm-tools");
    const sub = element("div", "", "rm-sub");
    const narrow = matchMedia("(max-width: 740px)");
    function align() {
      if (narrow.matches) {
        bar.parentElement.after(sub);
        sub.append(actions);
        if (nav) sub.append(nav);
      } else {
        if (nav) bar.insertBefore(nav, tools);
        bar.insertBefore(actions, tools);
        sub.remove();
      }
    }
    narrow.addEventListener("change", align);
    align();

    for (const id of ["redactToggle", "calmToggle", "danmakuToggle"]) {
      const button = document.getElementById(id);
      if (!button) continue;
      const key = styleKey + ":" + id;
      try {
        const saved = sessionStorage.getItem(key);
        if (saved !== null && saved !== button.getAttribute("aria-pressed")) button.click();
      } catch (_) { /* private mode */ }
      button.addEventListener("click", () => {
        try {
          sessionStorage.setItem(key, button.getAttribute("aria-pressed"));
        } catch (_) { /* private mode */ }
      });
    }
  }

  function initToolbar(config) {
    if (!compact) alignReportToolbar();
    const tools = document.querySelector(".rm-tools");
    if (compact) {
      for (const button of tools.querySelectorAll("[data-skin]")) {
        button.setAttribute("aria-pressed", String(button.dataset.skin === mode));
      }
    }
    config.querySelector(".quit").before(tools.querySelector(".skins").cloneNode(true));
    for (const button of document.querySelectorAll("button[data-skin]")) {
      button.addEventListener("click", async () => {
        const style = button.dataset.skin;
        if (style === mode) return;
        try {
          localStorage.setItem(styleKey, style);
        } catch (_) { /* private mode */ }
        window.webkit?.messageHandlers?.rage?.postMessage({ action: "style", value: style });
        const url = new URL(reportUrlFor(style), document.baseURI);
        if (config.open) url.searchParams.set("panel", document.getElementById("lab").hidden ? "words" : "lab");
        if (scrollY > 150) {
          const here = Array.from(document.querySelectorAll("main section[id]"))
            .filter((section) => section.getBoundingClientRect().top < innerHeight * 0.48).at(-1);
          if (here) url.hash = here.id;
        }
        if (offline) await saving;
        location.href = url.href;
      });
    }
  }

  function mountSettings() {
    document.body.insertAdjacentHTML("beforeend", `
      <dialog id="config" aria-labelledby="cf-title" class="rm-dialog">
        <div class="cf-head"><h2 id="cf-title"><svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m10 2-.55 2.36-2 .9-2.17-1.22-2.82 4.8 1.95 1.61v2.97L2.5 15l2.78 4.86 2.28-1.14 1.94.85L10 22h4l.6-2.48 2-.85 2.08 1.16 2.82-4.8-1.9-1.63v-2.92l1.9-1.57-2.81-4.85-2.18 1.17-1.94-.85L14 2z"/><circle cx="12" cy="12" r="3.3"/></svg>设置</h2>
          <button type="button" class="quit" aria-label="关闭设置" data-close><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m6 6 12 12M6 18 18 6"/></svg></button>
        </div>
        <div class="cf-body">
          <div class="tone-row"><span class="tone-title">外观</span><label for="auto">跟随系统</label><button id="auto" type="button" class="auto-switch" role="switch" aria-label="跟随系统" aria-checked="false"></button></div>
          <div class="cf-tabs" role="tablist">
           <button role="tab" id="wordTab" aria-controls="words" aria-selected="true"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5a2 2 0 0 1 2-2h13v14H6a2 2 0 1 0 0 4h13M8 7h7m-7 4h4m5.5 6v4"/></svg>自定义词库</button>
           <button role="tab" id="labTab" aria-controls="lab" aria-selected="false"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3h8m-6 0v7L4 19a1.5 1.5 0 0 0 1.3 2h13.4a1.5 1.5 0 0 0 1.3-2l-6-9V3M7.5 14h9"/></svg>评分测试台</button>
          </div>
          <div role="tabpanel" id="words" aria-labelledby="wordTab">
            <div id="basic">
              <form id="addForm">
              <label for="entry">添加词条</label>
              <div class="newword">
                <select id="category" aria-label="分类">
                  <option value="profanity">脏话 / 辱骂</option>
                  <option value="rework">返工指令</option>
                  <option value="despair">无语 / 失望</option>
                  <option value="doubt">质疑 / 反问</option>
                  <option value="repeat">重复 / 复读</option>
                  <option value="punctuation">标点 / 音量</option>
                </select>
                <input id="entry" autocomplete="off" aria-label="新词条" maxlength="42" placeholder="输入你常说的话" required>
                <button class="u-btn primary"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M12 5v14"/></svg>添加</button>
              </div></form>
              <div class="wordtitle"><label>我的词条 <span id="wordtotal"></span></label><button type="button" id="defaults">恢复默认</button></div>
              <div id="mine"></div>
            </div>
            <div id="advanced" hidden>
              <textarea id="lexiconEditor" aria-label="完整词库 JSON" spellcheck="false"></textarea>
              <div class="editor-actions">
                <button type="button" class="u-btn primary" id="lexiconSave">保存</button>
                <button type="button" class="u-btn" id="lexiconRescan">保存并重算全部</button>
              </div>
            </div>
            <div class="cf-foot">
              <div><span role="status" id="wordNote"></span> <button type="button" id="advancedToggle">高级编辑</button></div>
              <button class="u-btn" id="goLab" type="button">试试新词</button></div>
          </div>
          <div role="tabpanel" id="lab" aria-labelledby="labTab" hidden>
            <form id="scoreForm">
              <label for="sentence">试试这句话</label>
              <div class="lab-box"><textarea id="sentence" rows="2" required maxlength="500" placeholder="输入一句话，看看命中了哪些词…"></textarea>
                <button type="submit" class="u-btn primary">测试评分</button></div>
              <div class="examples"><span>试一句</span>
                <button type="button">又错了，重写！！</button>
                <button type="button">Claude，你个废物！</button>
                <button type="button">Fxxk Dario</button></div>
            </form>
            <div id="reading" role="status" aria-live="polite"><span class="empty-result">测试不会写入报告，也不影响破防指数。</span></div>
          </div>
        </div>
      </dialog>
    `);
  }

  function initSettings(onTest) {
    if (document.getElementById("config")) return;
    mountSettings();
    const $ = (id) => document.getElementById(id);
    const config = $("config");
    const words = $("words");
    const lab = $("lab");
    const sentence = $("sentence");
    const reading = $("reading");
    const entry = $("entry");
    const note = $("wordNote");
    const editor = $("lexiconEditor");
    const reset = $("defaults");
    const rescore = $("lexiconRescan");
    const advanced = $("advanced");
    let generation = 0;
    let busy = false;
    let loaded = false;
    let hasCustom = false;
    let confirmTimer;
    initToolbar(config);
    initAppearance(config);

    function clearScore() {
      generation++;
      $("stage")?.remove();
      reading.classList.remove("hot");
      reading.textContent = "测试不会写入报告，也不影响破防指数。";
    }

    function selectLab(test) {
      words.hidden = test;
      lab.hidden = !test;
      $("wordTab").setAttribute("aria-selected", String(!test));
      $("labTab").setAttribute("aria-selected", String(test));
      if (!test) clearScore();
      cancelConfirmation();
      config.scrollTop = 0;
    }

    function openSettings(test = false) {
      selectLab(test);
      advanced.hidden = true;
      $("basic").hidden = false;
      $("advancedToggle").textContent = "高级编辑";
      config.showModal();
      $(test ? "labTab" : "wordTab").focus({ preventScroll: true });
      if (!offline) updateWords();
    }

    function showNote(text, error = false) {
      note.textContent = text;
      note.classList.toggle("is-error", error);
    }

    function cancelConfirmation() {
      if (!confirmTimer) return;
      clearTimeout(confirmTimer);
      confirmTimer = null;
      reset.textContent = "恢复默认";
      rescore.textContent = "保存并重算全部";
      showNote("");
    }

    function confirmAgain(button, message) {
      if (button.textContent === "再点一次确认") {
        cancelConfirmation();
        return true;
      }
      cancelConfirmation();
      showNote(message, true);
      button.textContent = "再点一次确认";
      confirmTimer = setTimeout(cancelConfirmation, 4000);
      return false;
    }

    function lockControls() {
      for (const control of words.querySelectorAll("input, select, textarea, button")) {
        control.disabled = busy || !loaded;
      }
      reset.disabled = busy || !loaded || !hasCustom;
    }

    function renderWords(payload) {
      const mine = $("mine");
      mine.replaceChildren();
      for (const [key, terms] of Object.entries(payload.custom_terms || {})) {
        for (const term of terms) {
          const chip = element("button", categoryMeta(key).label + " · " + term + "  ×");
          chip.title = "删除「" + term + "」";
          chip.setAttribute("aria-label", chip.title);
          chip.onclick = () => updateWords({ action: "remove", category: key, term });
          mine.append(chip);
        }
      }
      $("wordtotal").textContent = "（" + mine.childElementCount + "）";
      hasCustom = payload.source === "custom";
      if (!mine.childElementCount) {
        mine.textContent = hasCustom ? "已设置自定义规则，可在高级编辑中查看。" : "还没有自定义词条，内置词库照常生效。";
      }
      editor.value = JSON.stringify(payload.lexicon, null, 2);
      loaded = true;
    }

    async function updateWords(body, recalculate = false) {
      if (busy || offline) return;
      busy = true;
      cancelConfirmation();
      lockControls();
      showNote(body ? "保存中…" : "读取词库…");
      try {
        const path = body?.action === "reset" ? "/api/lexicon/reset" : "/api/lexicon";
        const result = await request(path, body ? { method: "POST", body } : {});
        renderWords(result);
        if (!body) {
          showNote("增删自动保存，不改变历史评分。");
          return;
        }
        clearScore();
        if (body.action === "add" && !result.notice) entry.value = "";
        if (recalculate) {
          showNote("已保存，正在重算历史评分…");
          await request("/api/rescore", { method: "POST", body: {} });
          location.reload();
        } else {
          showNote(result.notice || "已保存，历史评分不变。");
        }
      } catch (error) {
        if (!body) loaded = false;
        showNote(error.message, true);
      } finally {
        busy = false;
        lockControls();
      }
    }

    $("addForm").onsubmit = async (event) => {
      event.preventDefault();
      const term = entry.value.trim();
      if (!term) return entry.focus();
      await updateWords({ action: "add", category: $("category").value, term });
      if (config.open && !words.hidden) entry.focus();
    };
    reset.onclick = () => {
      if (confirmAgain(reset, "将清空全部自定义词条、正则和排除规则。")) {
        updateWords({ action: "reset" });
      }
    };
    $("advancedToggle").onclick = () => {
      cancelConfirmation();
      advanced.hidden = !advanced.hidden;
      $("basic").hidden = !advanced.hidden;
      $("advancedToggle").textContent = advanced.hidden ? "高级编辑" : "返回词条";
      showNote(advanced.hidden ? "增删自动保存，不改变历史评分。" : "只保存新增规则，内置词条不可删除。");
    };
    function saveEditor(recalculate) {
      try {
        const lexicon = JSON.parse(editor.value);
        if (!lexicon || typeof lexicon !== "object" || Array.isArray(lexicon)) {
          throw new Error("词库必须是 JSON 对象");
        }
        updateWords({ lexicon }, recalculate);
      } catch (error) {
        showNote(error.message, true);
      }
    }
    $("lexiconSave").onclick = () => saveEditor(false);
    rescore.onclick = () => {
      if (confirmAgain(rescore, "保存后将按新词库重算全部历史评分。")) saveEditor(true);
    };

    async function testScore() {
      const text = sentence.value.trim();
      if (!text) return sentence.focus();
      clearScore();
      const current = generation;
      reading.textContent = "评分中…";
      try {
        const result = await request("/api/score", { method: "POST", body: { text } });
        if (current !== generation) return;
        const hits = Object.entries(result.matches)
          .map(([key, group]) => categoryMeta(key).label + "：" + group.join("、")).join(" · ");
        const description = element("div", "");
        description.append(
          element("b", result.is_event ? "达到破防标准" : "未达到破防标准"),
          element("small", hits || "没有命中词条")
        );
        reading.classList.toggle("hot", result.is_event);
        reading.replaceChildren(element("strong", result.score.toFixed(2)), description);
        onTest?.(text, result.matches, reading);
      } catch (error) {
        if (current === generation) reading.textContent = error.message;
      }
    }
    sentence.oninput = clearScore;
    $("scoreForm").onsubmit = (event) => {
      event.preventDefault();
      testScore();
    };
    for (const button of lab.querySelectorAll(".examples button")) {
      button.onclick = () => {
        sentence.value = button.textContent;
        testScore();
      };
    }
    if (offline) {
      lockControls();
      $("labTab").disabled = true;
      $("mine").textContent = "侧栏为只读，请在本地报告中编辑词库或测试评分。";
      showNote("");
    }
    $("settingsToggle").onclick = () => openSettings();
    $("wordTab").onclick = () => selectLab(false);
    $("labTab").onclick = () => selectLab(true);
    $("goLab").onclick = () => {
      selectLab(true);
      sentence.focus();
    };
    config.querySelector(".cf-tabs").onkeydown = (event) => {
      if (!offline && ["ArrowLeft", "ArrowRight"].includes(event.key)) {
        event.preventDefault();
        selectLab(lab.hidden);
        $(lab.hidden ? "wordTab" : "labTab").focus();
      }
    };
    config.addEventListener("close", () => {
      clearScore();
      cancelConfirmation();
    });
    for (const dialog of document.querySelectorAll(".rm-dialog")) {
      dialog.querySelector("[data-close]").onclick = () => dialog.close();
      dialog.addEventListener("click", (event) => {
        if (event.target !== dialog) return;
        const r = dialog.getBoundingClientRect();
        if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dialog.close();
      });
    }
    const panel = params.get("panel");
    if (panel === "words" || panel === "lab") {
      openSettings(!offline && panel === "lab");
      const url = new URL(location.href);
      url.searchParams.delete("panel");
      try { history.replaceState(null, "", url); } catch (_) { /* sandboxed frame */ }
    }
    document.documentElement.dataset.settingsReady = "1";
  }


  function initTooltips() {
    if (document.getElementById("rageTip")) return;
    const tip = document.createElement("div");
    tip.id = "rageTip";
    tip.className = "rage-tip";
    tip.setAttribute("role", "tooltip");
    tip.setAttribute("aria-hidden", "true");
    document.body.appendChild(tip);
    let current = null;

    function hide() {
      tip.classList.remove("show");
      tip.setAttribute("aria-hidden", "true");
      current = null;
    }

    function show(el) {
      const text = el.getAttribute("data-tip");
      if (!text) return;
      current = el;
      tip.textContent = text;
      tip.classList.add("show");
      tip.setAttribute("aria-hidden", "false");
      const rect = el.getBoundingClientRect();
      const box = tip.getBoundingClientRect();
      let left = rect.left + rect.width / 2 - box.width / 2;
      left = Math.max(12, Math.min(left, window.innerWidth - box.width - 12));
      let top = rect.top - box.height - 10;
      if (top < 12) top = rect.bottom + 10;
      tip.style.left = `${left}px`;
      tip.style.top = `${top}px`;
    }

    document.addEventListener("mouseover", (event) => {
      const el = event.target.closest?.("[data-tip]");
      if (el && el !== current) show(el);
    });
    document.addEventListener("mouseout", (event) => {
      if (!current) return;
      const el = event.target.closest?.("[data-tip]");
      if (el !== current) return;
      if (event.relatedTarget && current.contains(event.relatedTarget)) return;
      hide();
    });
    document.addEventListener("focusin", (event) => {
      const el = event.target.closest?.("[data-tip]");
      if (el) show(el);
    });
    document.addEventListener("focusout", hide);
    window.addEventListener("scroll", hide, { passive: true });
    window.addEventListener("resize", hide);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") hide();
    });
  }

  window.RageReport = {
    token,
    compact,
    period,
    mode,
    params,
    WEEKDAYS,
    api,
    request,
    initSettings,
    element,
    loadReport,
    reportUrlFor,
    openWidgetTarget,
    todayLabel,
    clip,
    esc,
    VENTING_TIP,
    hasVenting,
    num,
    one,
    pad,
    shortTs,
    shortDate,
    rangeLabel,
    archiveNo,
    isoWeek,
    levelFor,
    previousWeekRate,
    categoryMeta,
    highlight,
    heatColorFun,
    heatColorSimple,
    weekdayOf,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTooltips, { once: true });
  } else {
    initTooltips();
  }
})();
