(() => {
  const params = new URLSearchParams(location.search);
  const token = params.get("token") || "";
  const style = params.get("style");
  if (style === "simple") document.documentElement.dataset.style = "simple";
  if (params.get("pinned") === "1") {
    const bar = document.getElementById("pinnedBar");
    if (bar) bar.hidden = false;
  }

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const bridge = (action, extra = {}) => {
    const handler = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.rage;
    if (handler) {
      handler.postMessage({ action, ...extra });
      return;
    }
    const tauri = window.__TAURI__;
    if (tauri && tauri.event && tauri.event.emit) {
      tauri.event.emit("rage-action", { action, ...extra });
      return;
    }
    console.log("[rage]", action, extra);
  };

  const fmt1 = (value) => (Number.isFinite(Number(value)) ? Number(value).toFixed(1) : "—");
  const pad = (value) => String(value).padStart(2, "0");

  async function api(path, query = {}, options = {}) {
    const url = new URL(path, location.origin);
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, value);
    }
    const response = await fetch(url, {
      ...options,
      headers: { "X-Rage-Token": token, ...(options.headers || {}) },
    });
    if (!response.ok) throw new Error(`${path} ${response.status}`);
    return response.json();
  }

  function isoWeek(dateString) {
    if (!dateString) return "—";
    const date = new Date(`${dateString}T00:00:00`);
    if (Number.isNaN(date.getTime())) return "—";
    const target = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
    const day = target.getUTCDay() || 7;
    target.setUTCDate(target.getUTCDate() + 4 - day);
    const yearStart = new Date(Date.UTC(target.getUTCFullYear(), 0, 1));
    return Math.ceil(((target - yearStart) / 86400000 + 1) / 7);
  }

  function shortTs(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  function relativeTime(value) {
    if (!value) return "尚未扫描";
    const then = new Date(value).getTime();
    if (Number.isNaN(then)) return "尚未扫描";
    const minutes = Math.max(0, Math.round((Date.now() - then) / 60000));
    if (minutes < 1) return "刚刚";
    if (minutes < 60) return `${minutes} 分钟前`;
    const hours = Math.round(minutes / 60);
    if (hours < 24) return `${hours} 小时前`;
    return `${Math.round(hours / 24)} 天前`;
  }

  function levelFor(index) {
    if (index >= 93) return { step: 4, label: "Ⅴ 级 · 濒临拔电", bean: "#bean-red" };
    if (index >= 72) return { step: 3, label: "Ⅳ 级 · 重度磨损", bean: "#bean-red" };
    if (index >= 48) return { step: 2, label: "Ⅲ 级 · 明显烦躁", bean: "#bean-angry" };
    if (index >= 22) return { step: 1, label: "Ⅱ 级 · 有点上火", bean: "#bean-angry" };
    return { step: 0, label: "Ⅰ 级 · 平稳", bean: "#bean-angry" };
  }

  function reportUrl(extra = {}) {
    const url = new URL("/report", location.origin);
    url.searchParams.set("token", token);
    if (style) url.searchParams.set("style", style);
    for (const [key, value] of Object.entries(extra)) url.searchParams.set(key, value);
    return url.pathname + url.search;
  }

  function renderSummary(data, status) {
    const index = Math.round(Number(data.index) || 0);
    const level = levelFor(index);

    const brandWeek = $(".brand small");
    if (brandWeek) brandWeek.textContent = `本周 · 第 ${isoWeek(data.latest_week)} 周`;
    const pill = $(".status-pill");
    if (pill) pill.textContent = level.label;
    const big = $(".big-score");
    if (big) big.textContent = String(index);
    const gauge = $(".simple-gauge-fill");
    if (gauge) gauge.style.setProperty("--v", `${index}%`);

    const delta = Number(data.delta_rate);
    const deltaText = Number.isFinite(delta)
      ? `较上期 <b>${delta >= 0 ? "+" : ""}${delta.toFixed(1)}</b>`
      : "暂无上期对照";
    const heroDelta = $(".hero-delta");
    if (heroDelta) {
      heroDelta.innerHTML =
        data.index_mode === "percentile"
          ? `高于你 <b>${index}%</b> 的历史周 · ${deltaText}`
          : `历史周不足 4 个，按绝对映射 · ${deltaText}`;
    }

    $$(".bean-step").forEach((step, i) => step.classList.toggle("active", i === level.step));
    $$(".hero-bean use, .brand-bean use").forEach((use) => {
      use.setAttribute("href", level.bean);
    });

    const stats = $$(".today-stat b");
    if (stats[0]) stats[0].textContent = String(data.today_events ?? 0);
    if (stats[1]) {
      const deltaHour = Number(data.last_hour_events) || 0;
      stats[1].textContent = `${deltaHour >= 0 ? "+" : ""}${deltaHour}`;
      stats[1].classList.toggle("up", deltaHour > 0);
    }
    if (stats[2]) stats[2].textContent = String(Math.round(Number(data.latest_week_rate) || 0));

    const values = Array.isArray(data.sparkline) ? data.sparkline.map(Number) : [];
    const sparkPath = $(".spark path");
    const sparkDot = $(".spark circle");
    if (sparkPath && values.length) {
      const max = Math.max(1, ...values);
      const last = Math.max(1, values.length - 1);
      const points = values.map((value, i) => {
        const x = 2 + (i / last) * 92;
        const y = 24 - (value / max) * 20;
        return [x, y];
      });
      sparkPath.setAttribute(
        "d",
        points.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ")
      );
      if (sparkDot) {
        const [x, y] = points[points.length - 1];
        sparkDot.setAttribute("cx", x.toFixed(1));
        sparkDot.setAttribute("cy", y.toFixed(1));
      }
    }

    const rows = $$(".mini-row");
    const models = (data.models || []).slice(0, rows.length);
    const maxRate = Math.max(1, ...models.map((model) => Number(model.rate) || 0));
    rows.forEach((row, i) => {
      const model = models[i];
      row.hidden = !model;
      if (!model) return;
      $(".mini-rank", row).textContent = pad(i + 1);
      $(".mini-model", row).textContent = model.model || "未记录";
      $(".mini-rate", row).textContent = fmt1(model.rate);
      const bar = $(".mini-track i", row);
      if (bar) bar.style.setProperty("--w", `${Math.max(6, (Number(model.rate) / maxRate) * 100).toFixed(0)}%`);
      row.classList.toggle("top", i === 0);
    });

    const latest = data.latest_case;
    if (latest) {
      const quote = $(".latest-case blockquote");
      if (quote) quote.textContent = latest.excerpt || latest.text || "";
      const time = $(".latest-case .case-time");
      if (time) time.textContent = shortTs(latest.ts);
      const foot = $(".case-foot span");
      if (foot) foot.textContent = `${latest.model || "未记录"} · ${latest.source_label || ""}`;
      const link = $("#caseLink");
      if (link) link.href = reportUrl({ case: latest.id });
    }

    const sourceLine = $(".sources");
    if (sourceLine && Array.isArray(data.sources)) {
      sourceLine.textContent = data.sources.map((item) => item.label).join(" / ");
    }

    const scanLabel = $("#scanLabel");
    if (scanLabel) {
      const lastScan = status && status.last_scan ? status.last_scan : null;
      scanLabel.textContent = lastScan ? relativeTime(lastScan.finished_at || lastScan.started_at) : "尚未扫描";
    }

    const full = $("#fullReportLink");
    if (full) full.href = reportUrl();
    const leader = $("#leaderLink");
    if (leader) leader.href = reportUrl({ view: "leaderboard" });
  }

  async function refresh() {
    try {
      const [data, status] = await Promise.all([
        api("/api/summary", { period: "7d", top_cases: 5, compact: 1 }),
        api("/api/status"),
      ]);
      renderSummary(data, status);
    } catch (error) {
      console.error(error);
      const scanLabel = $("#scanLabel");
      if (scanLabel) scanLabel.textContent = "读取失败";
    }
  }

  function wire() {
    const pin = () => bridge("pin");
    ["pinBtn", "pinAction"].forEach((id) => $(`#${id}`)?.addEventListener("click", (event) => {
      event.preventDefault();
      pin();
    }));
    $("#closeBtn")?.addEventListener("click", (event) => {
      event.preventDefault();
      bridge("close");
    });
    $("#unpinBtn")?.addEventListener("click", (event) => {
      event.preventDefault();
      bridge("unpin");
    });
    $("#refreshBtn")?.addEventListener("click", async (event) => {
      event.preventDefault();
      const button = event.currentTarget;
      button.disabled = true;
      try {
        await api("/api/scan", {}, { method: "POST" });
        await refresh();
      } catch (error) {
        console.error(error);
      } finally {
        button.disabled = false;
      }
    });
    $$('a[href^="/report"]').forEach((link) => {
      link.addEventListener("click", (event) => {
        if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.rage) {
          event.preventDefault();
          bridge("openReport", { url: link.href });
        }
      });
    });
  }

  if (params.get("debug")) {
    setTimeout(() => {
      const panel = document.getElementById("ragePanel");
      const rect = panel.getBoundingClientRect();
      document.title = `DEBUG vw=${innerWidth} scroll=${document.documentElement.scrollWidth} panel=${rect.width.toFixed(1)} left=${rect.left.toFixed(1)} right=${rect.right.toFixed(1)} dpr=${devicePixelRatio}`;
    }, 1200);
  }

  wire();
  refresh();
  setInterval(refresh, 30000);
  if (window.EventSource && !params.get("nosse")) {
    try {
      const stream = new EventSource(`/events?token=${encodeURIComponent(token)}`);
      stream.addEventListener("summary", () => refresh());
    } catch (error) {
      console.error(error);
    }
  }
})();
