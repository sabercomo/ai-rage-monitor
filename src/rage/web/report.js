(() => {
  const params = new URLSearchParams(location.search);
  const token = params.get("token") || "";
  let period = params.get("period") || "30d";
  let redacted = params.get("redact") === "1";
  let currentData = null;

  const $ = (selector, root = document) => root.querySelector(selector);
  const esc = (value) =>
    String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  const num = (value) => Number(value || 0).toLocaleString("zh-CN");
  const one = (value) => (Number.isFinite(Number(value)) ? Number(value).toFixed(1) : "—");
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

  function shortTs(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  function levelFor(index) {
    if (index >= 93) return { label: "Ⅴ 级 · 濒临拔电", tone: "red" };
    if (index >= 72) return { label: "Ⅳ 级 · 重度磨损", tone: "red" };
    if (index >= 48) return { label: "Ⅲ 级 · 明显烦躁", tone: "orange" };
    if (index >= 22) return { label: "Ⅱ 级 · 有点上火", tone: "orange" };
    return { label: "Ⅰ 级 · 平稳", tone: "teal" };
  }

  function renderHeader(data, status) {
    const index = Math.round(Number(data.index) || 0);
    const level = levelFor(index);
    $("#periodBadge").textContent = `${data.period_label} · 本地`;
    $("#metaPeriod").textContent = data.period_label;
    $("#metaSample").textContent = `${num(data.human_messages)} 条用户消息 · ${num(data.events)} 次破防`;
    $("#metaSources").textContent = (data.sources || []).map((item) => item.label).join("、") || "—";
    $("#metaScan").textContent = status?.last_scan?.finished_at ? shortTs(status.last_scan.finished_at) : "尚未扫描";
    $("#footerScan").textContent = status?.last_scan?.finished_at
      ? `最近扫描 ${shortTs(status.last_scan.finished_at)} · ${status.db || ""}`
      : "尚未扫描 · 先运行 rage scan";

    $("#heroScore").textContent = String(index);
    $("#statusLabel").textContent = level.label;
    $("#heroBar").style.width = `${index}%`;
    const delta = Number(data.latest_week_rate) - Number(data.baseline);
    const deltaText = Number.isFinite(delta)
      ? `较基线 <b class="t-red">${delta >= 0 ? "+" : ""}${delta.toFixed(1)}</b>`
      : "还没有足够的周对照";
    $("#heroDelta").innerHTML =
      data.index_mode === "percentile"
        ? `高于你 <b class="t-red">${index}%</b> 的历史周 · ${deltaText}`
        : `历史周不足 4 个，按绝对映射 · ${deltaText}`;
    $("#weekRate").textContent = one(data.latest_week_rate);
    $("#baselineRate").textContent = one(data.baseline);
    $("#weeksAvailable").textContent = String(data.weeks_available ?? 0);

    $("#statMessages").textContent = num(data.human_messages);
    $("#statEvents").textContent = num(data.events);
    $("#statRate").textContent = one(data.rate);
    $("#statWeeks").textContent = String(data.weeks_available ?? 0);

    const transition = data.transition || {};
    $("#transitionRate").textContent = one(transition.rate);
    $("#transitionBaseline").textContent = one(transition.baseline);
    if (transition.n) {
      const lift = transition.lift_pct;
      const liftText = lift === null || lift === undefined ? "样本不足，无法算变化" : `${lift >= 0 ? "+" : ""}${lift.toFixed(0)}%`;
      $("#transitionNote").textContent = `n=${num(transition.n)} 次认错/防御；相对基线 ${liftText}。${transition.reliable ? "" : "样本量偏小，先当作线索。"}`;
    } else {
      $("#transitionNote").textContent = "还没有识别到 AI 认错或防御措辞。";
    }
  }

  function renderTrend(data) {
    const container = $("#trendChart");
    const weeks = (data.weekly || []).slice(-12);
    if (weeks.length < 2) {
      container.innerHTML = '<p class="text-sm t-tertiary">至少需要两周数据才能画趋势。</p>';
      return;
    }
    const W = Math.max(container.clientWidth || 680, 320);
    const H = 300;
    const pad = { left: 42, right: 16, top: 20, bottom: 34 };
    const plotW = W - pad.left - pad.right;
    const plotH = H - pad.top - pad.bottom;
    const maxRate = Math.max(10, ...weeks.map((week) => Number(week.rate) || 0));
    const yMax = Math.ceil(maxRate / 5) * 5;
    const x = (i) => pad.left + (i / (weeks.length - 1)) * plotW;
    const y = (value) => pad.top + plotH - (value / yMax) * plotH;
    const points = weeks.map((week, i) => [x(i), y(Number(week.rate) || 0)]);
    const line = points.map(([px, py], i) => `${i === 0 ? "M" : "L"}${px.toFixed(1)} ${py.toFixed(1)}`).join(" ");
    const area = `${line} L ${points[points.length - 1][0].toFixed(1)} ${pad.top + plotH} L ${points[0][0].toFixed(1)} ${pad.top + plotH} Z`;
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((ratio) => Math.round(yMax * ratio));
    const grid = ticks.map((tick) => `<line x1="${pad.left}" x2="${pad.left + plotW}" y1="${y(tick)}" y2="${y(tick)}" stroke="var(--border-hairline)" stroke-width="1"/><text x="${pad.left - 8}" y="${y(tick) + 3}" text-anchor="end" font-size="10" fill="var(--ink-tertiary)">${tick}</text>`).join("");
    const baselineY = y(Number(data.baseline) || 0);
    const baseline = `<line x1="${pad.left}" x2="${pad.left + plotW}" y1="${baselineY}" y2="${baselineY}" stroke="var(--ink-tertiary)" stroke-width="1" stroke-dasharray="4 4" opacity=".65"/><text x="${pad.left + plotW}" y="${baselineY - 5}" text-anchor="end" font-size="10" fill="var(--ink-tertiary)">基线 ${one(data.baseline)}</text>`;
    const labels = weeks.map((week, i) => {
      if (i % 2 && i !== weeks.length - 1) return "";
      return `<text x="${x(i)}" y="${H - 12}" text-anchor="middle" font-size="10" fill="var(--ink-tertiary)">${esc((week.week_start || "").slice(5))}</text>`;
    }).join("");
    const dots = points.map(([px, py], i) => `<circle cx="${px}" cy="${py}" r="${i === points.length - 1 ? 4 : 2.5}" fill="${i === points.length - 1 ? "var(--accent-red)" : "var(--bg-card)"}" stroke="var(--accent-red)" stroke-width="2"><title>${esc(weeks[i].week_start)} · ${one(weeks[i].rate)}/100 · ${num(weeks[i].human_messages)} 条</title></circle>`).join("");

    container.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="每周破防率折线图">
      <defs><linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="var(--accent-red)" stop-opacity=".18"/><stop offset="100%" stop-color="var(--accent-red)" stop-opacity="0"/></linearGradient></defs>
      ${grid}${baseline}
      <path d="${area}" fill="url(#trendFill)"/>
      <path d="${line}" fill="none" stroke="var(--accent-red)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
      ${dots}${labels}
    </svg>`;
  }

  function renderLeaderboard(data) {
    const body = $("#leaderboardBody");
    const models = data.models || [];
    if (!models.length) {
      body.innerHTML = '<p class="py-6 text-sm t-tertiary">还没有达到上榜门槛的模型。</p>';
      return;
    }
    const scaleMax = Math.max(30, ...models.map((model) => Number(model.ci_high) || 0)) * 1.08;
    body.innerHTML = models.map((model, i) => {
      const low = (Number(model.ci_low) / scaleMax) * 100;
      const high = (Number(model.ci_high) / scaleMax) * 100;
      const rate = (Number(model.rate) / scaleMax) * 100;
      const sample = model.min_met ? "" : '<span class="ml-1.5 px-1.5 py-0.5 rounded text-[10px] border border-[var(--border-strong)] t-tertiary">样本不足</span>';
      return `<div class="grid grid-cols-[36px_minmax(160px,1.5fr)_70px_64px_minmax(150px,1.2fr)_80px] gap-4 items-center py-3.5 border-b border-[var(--border-hairline)] hover:bg-[var(--bg-subtle)] rounded-lg px-1 -mx-1 transition-colors" role="row">
        <span class="font-num text-sm ${i === 0 ? "font-bold t-red" : "font-medium t-tertiary"}">${pad(i + 1)}</span>
        <span><b class="block text-sm font-semibold t-primary">${esc(model.model)}${sample}</b><small class="block text-[11px] t-tertiary mt-0.5">${esc(model.source_label)}</small></span>
        <span class="font-num text-sm text-right t-secondary tabular">${num(model.messages)}</span>
        <span class="font-num text-base font-semibold text-right ${i === 0 ? "t-red" : "t-primary"} tabular">${one(model.rate)}</span>
        <span class="relative h-6 flex items-center pl-2" title="${esc(model.model)} · 每百条 ${one(model.rate)} · 95% ${one(model.ci_low)}–${one(model.ci_high)}">
          <span class="relative w-full h-2 rounded-full bg-[var(--bg-muted)]">
            <span class="absolute top-0 left-0 h-full rounded-full bg-[var(--accent-red)] opacity-20" style="width:${rate.toFixed(1)}%"></span>
            <span class="absolute top-1/2 -translate-y-1/2 h-[2px] bg-[var(--accent-red)]" style="left:${low.toFixed(1)}%;width:${Math.max(0.5, high - low).toFixed(1)}%"></span>
            <span class="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-2.5 rounded-full bg-[var(--bg-card)] border-2 border-[var(--accent-red)]" style="left:${rate.toFixed(1)}%"></span>
          </span>
        </span>
        <span class="text-right"><span class="inline-flex px-2.5 py-0.5 rounded-full text-[11px] font-medium surface-subtle t-secondary">${esc(model.trigger || "—")}</span></span>
      </div>`;
    }).join("");
  }

  function renderCategories(data) {
    const box = $("#categoryBars");
    const categories = data.categories || [];
    if (!categories.length) {
      box.innerHTML = '<p class="text-sm t-tertiary">这个区间没有破防事件。</p>';
      return;
    }
    const max = Math.max(...categories.map((item) => Number(item.percent) || 0), 1);
    box.innerHTML = categories.map((item) => `<div class="grid grid-cols-[110px_minmax(0,1fr)_64px] gap-3 items-center">
      <span class="text-xs font-medium t-secondary">${esc(item.label)}</span>
      <span class="h-2.5 rounded-full bg-[var(--bg-muted)] overflow-hidden"><span class="block h-full rounded-full bg-[var(--accent-red)]" style="width:${Math.max(2, (Number(item.percent) / max) * 100).toFixed(1)}%"></span></span>
      <span class="text-right font-num text-xs t-primary tabular">${one(item.percent)}%</span>
    </div>`).join("");
  }

  function renderCases(data) {
    const box = $("#casesList");
    const cases = data.top_cases || [];
    if (!cases.length) {
      box.innerHTML = '<div class="surface-card rounded-2xl p-6 text-sm t-tertiary">这个区间没有破防事件。</div>';
      return;
    }
    box.innerHTML = "";
    cases.forEach((item) => {
      const card = document.createElement("article");
      card.className = "surface-card rounded-2xl p-5 sm:p-6";
      const tags = (item.categories || []).map((label) => `<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-[var(--accent-red-soft)] t-red">${esc(label)}</span>`).join(" ");
      card.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2 text-[11px] t-tertiary">
            <span class="font-mono">${esc(shortTs(item.ts))}</span>
            <span>·</span><span>${esc(item.model || "未记录")}</span>
            <span>·</span><span>${esc(item.source_label || "")}</span>
          </div>
          <span class="font-num text-sm font-bold t-red">${one(item.score)}</span>
        </div>
        <blockquote class="mt-3 text-sm leading-relaxed t-primary m-0 border-l-2 border-[var(--accent-red)] pl-3">${esc(item.excerpt || item.text || "")}</blockquote>
        <div class="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div class="flex flex-wrap gap-1.5">${tags}</div>
          <button class="case-open inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-[var(--border-strong)] bg-[var(--bg-card)] t-secondary hover:t-primary transition-colors" data-id="${esc(item.id)}">看上下文</button>
        </div>`;
      const prev = item.prev_assistant_text;
      if (prev) {
        const p = document.createElement("p");
        p.className = "mt-3 text-xs leading-relaxed t-tertiary m-0";
        p.textContent = `上一轮 AI：${prev}`;
        card.appendChild(p);
      }
      box.appendChild(card);
    });
    box.querySelectorAll(".case-open").forEach((button) => {
      button.addEventListener("click", () => openCase(button.dataset.id));
    });
  }

  async function openCase(id) {
    const dialog = $("#caseDialog");
    $("#dialogTitle").textContent = "证据上下文";
    $("#dialogSubtitle").textContent = id;
    const body = $("#dialogBody");
    body.innerHTML = '<p class="t-tertiary text-sm">读取中…</p>';
    dialog.showModal();
    try {
      const data = await api("/api/case", { id, context: 3, redact: redacted ? 1 : 0 });
      $("#dialogSubtitle").textContent = `${shortTs(data.ts)} · ${data.model || "未记录"} · ${data.source_label || ""}`;
      body.innerHTML = "";
      (data.context || []).forEach((item) => {
        const row = document.createElement("div");
        row.className = `rounded-xl p-3 ${item.is_focus ? "bg-[var(--accent-red-soft)] border border-[var(--accent-red-border)]" : "surface-subtle"}`;
        const who = document.createElement("div");
        who.className = "text-[10px] font-semibold tracking-wider uppercase t-tertiary mb-1";
        who.textContent = `${item.role === "user" ? "你" : "AI"}${item.is_focus ? " · 案发" : ""}`;
        const text = document.createElement("div");
        text.className = "text-sm leading-relaxed t-primary whitespace-pre-wrap";
        text.textContent = item.text || "";
        row.append(who, text);
        body.appendChild(row);
      });
    } catch (error) {
      body.innerHTML = `<p class="t-red text-sm">读取失败：${esc(error.message)}</p>`;
    }
  }

  function render(data, status) {
    currentData = data;
    renderHeader(data, status);
    renderTrend(data);
    renderLeaderboard(data);
    renderCategories(data);
    renderCases(data);
  }

  async function refresh() {
    try {
      const [data, status] = await Promise.all([
        api("/api/summary", { period, top_cases: 12, redact: redacted ? 1 : 0 }),
        api("/api/status"),
      ]);
      render(data, status);
    } catch (error) {
      console.error(error);
      $("#heroDelta").textContent = `读取本地数据失败：${error.message}`;
    }
  }

  function setPeriod(next) {
    period = next;
    document.querySelectorAll("#periodSwitch button").forEach((button) => {
      const active = button.dataset.period === next;
      button.classList.toggle("bg-[var(--bg-card)]", active);
      button.classList.toggle("t-primary", active);
      button.classList.toggle("shadow-sm", active);
      button.classList.toggle("t-secondary", !active);
    });
    refresh();
  }

  document.querySelectorAll("#periodSwitch button").forEach((button) => {
    button.addEventListener("click", () => setPeriod(button.dataset.period));
  });
  const redactBtn = $("#redactToggle");
  redactBtn.setAttribute("aria-pressed", redacted ? "true" : "false");
  redactBtn.addEventListener("click", () => {
    redacted = !redacted;
    redactBtn.setAttribute("aria-pressed", redacted ? "true" : "false");
    redactBtn.classList.toggle("t-red", redacted);
    refresh();
  });
  $("#closeDialog").addEventListener("click", () => $("#caseDialog").close());
  $("#caseDialog").addEventListener("click", (event) => {
    if (event.target === $("#caseDialog")) $("#caseDialog").close();
  });

  setPeriod(period);
  if (params.get("view") === "leaderboard") {
    setTimeout(() => $("#leaderboard")?.scrollIntoView({ behavior: "smooth", block: "start" }), 400);
  }
})();
