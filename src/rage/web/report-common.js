/* Shared, local-only data layer for both confirmed report designs. */
(() => {
  "use strict";

  const params = new URLSearchParams(location.search);
  const token = params.get("token") || "";
  const period = params.get("period") || "90d";
  const styleParam = params.get("style");
  const mode = document.documentElement.dataset.mode || "fun";

  let savedMode = null;
  try {
    savedMode = localStorage.getItem("rage-mode");
  } catch (_) {
    savedMode = null;
  }
  if (!styleParam && savedMode && savedMode !== mode) {
    const query = new URLSearchParams(location.search);
    query.set("style", savedMode);
    location.replace(`/report?${query.toString()}`);
    return;
  }
  if (styleParam === "fun" || styleParam === "simple") {
    try {
      localStorage.setItem("rage-mode", styleParam);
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
    if (!value) return "#FFF8E7";
    if (value <= 2) return "#FFE4B5";
    if (value <= 4) return "#FFB84D";
    if (value <= 7) return "#FF7A2F";
    if (value <= 10) return "#E61C24";
    return "#8B0000";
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

  async function api(path, query = {}) {
    const url = new URL(path, location.origin);
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, value);
      }
    }
    const response = await fetch(url, { headers: { "X-Rage-Token": token } });
    if (!response.ok) throw new Error(`${path} ${response.status}`);
    return response.json();
  }

  async function loadReport() {
    const [data, status] = await Promise.all([
      api("/api/summary", { period, top_cases: 3 }),
      api("/api/status").catch(() => null),
    ]);
    return { data, status };
  }

  function reportUrlFor(style) {
    const query = new URLSearchParams(location.search);
    query.set("style", style);
    return `/report?${query.toString()}`;
  }

  function todayLabel() {
    const date = new Date();
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  window.RageReport = {
    token,
    period,
    mode,
    params,
    WEEKDAYS,
    api,
    loadReport,
    reportUrlFor,
    todayLabel,
    clip,
    esc,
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
})();
