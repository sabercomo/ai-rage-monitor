/* 简洁版 · real-data renderer for src/rage/web/report-simple.html */
(() => {
  "use strict";

  const R = window.RageReport;
  if (!R) return;

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const root = document.documentElement;
  const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let data = null;
  let status = null;
  let cases = [];
  let theme = "light";
  try {
    theme = localStorage.getItem("rage-theme") || "light";
  } catch (_) {
    theme = "light";
  }

  const tooltip = $("#globalTooltip");
  function showTooltip(html, x, y) {
    tooltip.innerHTML = html;
    tooltip.style.left = `${x}px`;
    tooltip.style.top = `${y}px`;
    tooltip.classList.add("visible");
    tooltip.setAttribute("aria-hidden", "false");
  }
  function hideTooltip() {
    tooltip.classList.remove("visible");
    tooltip.setAttribute("aria-hidden", "true");
  }

  function toastError(message) {
    const banner = $("#errorBanner");
    if (banner) banner.hidden = false;
    const text = $("#errorText");
    if (text) text.textContent = `读取本地数据失败：${message}。请确认 rage serve 仍在运行。`;
    const delta = $("#heroDeltaLine");
    if (delta) delta.textContent = "读取本地数据失败。";
  }

  function applyTheme(next, save = true) {
    theme = next;
    root.setAttribute("data-theme", next);
    $$(".theme-toggle-btn").forEach((button) => {
      const sun = button.querySelector(".icon-sun");
      const moon = button.querySelector(".icon-moon");
      const label = button.querySelector(".theme-label");
      if (next === "dark") {
        if (sun) sun.classList.remove("hidden");
        if (moon) moon.classList.add("hidden");
        if (label) label.textContent = "浅色";
      } else {
        if (sun) sun.classList.add("hidden");
        if (moon) moon.classList.remove("hidden");
        if (label) label.textContent = "深色";
      }
    });
    if (save) {
      try {
        localStorage.setItem("rage-theme", next);
      } catch (_) {
        /* private mode */
      }
    }
    if (data) renderTrendChart();
  }

  function renderMasthead() {
    const week = R.isoWeek(data.latest_week || data.period_end);
    $("#archiveBadge").textContent = `本地情绪档案 · ${week.year} 年第 ${week.week} 周`;
    $("#archiveSticker").textContent = `${data.period_label} · 真实数据`;
    $("#archiveNo").textContent = R.archiveNo(data.period_end);
    $("#metaPeriod").textContent = R.rangeLabel(data.period_start, data.period_end);
    $("#metaSample").textContent = `${R.num(data.human_messages)} 条用户消息 / ${R.num(data.human_conversations)} 个会话`;
    $("#metaSources").textContent = (data.sources || []).map((item) => item.label).join("、") || "—";
    const scan = status && status.last_scan && status.last_scan.finished_at;
    $("#sideNote").innerHTML = `只读本机日志，不上传原文。<br>数据来自本机 SQLite，最近扫描 ${scan ? R.shortTs(scan) : "尚未扫描"}`;
    $("#footerVersion").textContent = `AI Rage Monitor，简洁版 v0.2，${R.todayLabel()}`;
    $("#footerTagline").textContent = "数据来自本机 SQLite · 未上传";
  }

  function renderHero() {
    const index = Math.round(Number(data.index) || 0);
    const level = R.levelFor(index);
    $("#levelText").textContent = level.simple;
    $("#heroDeltaLine").innerHTML =
      data.index_mode === "percentile"
        ? `高于你 <b class="t-red font-semibold">${index}%</b> 的历史周；${deltaLine()}`
        : `历史周不足 4 个，按绝对映射；${deltaLine()}`;
    $("#heroFoot").innerHTML =
      `本周每 100 条消息有 <b class="font-num text-sm t-primary font-semibold">${R.one(data.latest_week_rate)}</b> 条破防事件，` +
      `你的基线是 <b class="font-num text-sm t-primary font-semibold">${R.one(data.baseline)}</b> 条。` +
      (data.index_mode === "percentile" ? "指数是个人历史百分位，不是临床诊断。" : "历史周不足 4 个，指数按绝对映射。");
    const meter = $("#heroMeter");
    meter.setAttribute("aria-valuenow", String(index));
    meter.setAttribute("aria-label", `破防指数 ${index}，满分 100`);
    requestAnimationFrame(() => requestAnimationFrame(() => meter.style.setProperty("--v", `${index}%`)));

    const score = $("#heroScore");
    score.textContent = "—";
    if (prefersReduced) {
      score.textContent = String(index);
      return;
    }
    const start = performance.now();
    const duration = 850;
    const tick = (now) => {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      score.textContent = String(Math.round(eased * index));
      if (progress < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function deltaLine() {
    const previous = R.previousWeekRate(data);
    if (previous === null) return "还没有上期可比。";
    const delta = Number(data.latest_week_rate) - previous;
    return `较上期 <b class="t-red font-semibold">${delta >= 0 ? "+" : ""}${delta.toFixed(1)}</b>。`;
  }

  function renderDiagnosis() {
    $("#findingCount").textContent = "3 条洞察";
    const worst = data.worst_week;
    if (worst) {
      const date = new Date(`${worst.week_start}T00:00:00`);
      const rate = Number(worst.rate) || 0;
      const gap = rate - Number(data.baseline || 0);
      $("#finding1Title").textContent = `${date.getMonth() + 1} 月最炸`;
      $("#finding1Text").textContent =
        `${date.getMonth() + 1} 月 ${date.getDate()} 日当周破防率 ${R.one(rate)}%，` +
        `${gap >= 0 ? "高于" : "低于"}基线 ${R.one(Math.abs(gap))} 个百分点。`;
      $("#finding1Note").textContent = `样本：${R.num(worst.human_messages)} 条消息`;
    } else {
      $("#finding1Title").textContent = "周数据还不够";
      $("#finding1Text").textContent = "至少需要一周有 5 条以上用户消息，才能看出最炸的一周。";
      $("#finding1Note").textContent = "样本不足";
    }

    const transition = data.transition || {};
    if (transition.n) {
      const liftValue = transition.lift_pct;
      const direction =
        liftValue === null || liftValue === undefined
          ? transition.rate >= transition.baseline
            ? "升到"
            : "降到"
          : liftValue >= 0
            ? "升到"
            : "降到";
      const lift =
        liftValue === null || liftValue === undefined
          ? "相对变化样本不足"
          : Math.abs(liftValue) < 1
            ? "基本持平"
            : `相对${liftValue >= 0 ? "增加" : "减少"} ${Math.abs(liftValue).toFixed(0)}%`;
      $("#finding2Title").textContent = "道歉之后更火";
      $("#finding2Text").textContent =
        `AI 说「抱歉 / 我理解错了」后的下一轮，破防率从 ${R.one(transition.baseline)}% ` +
        `${direction} ${R.one(transition.rate)}%，${lift}。`;
      $("#finding2Note").textContent = `n = ${R.num(transition.n)} 次防御 / 认错回复${transition.reliable ? "" : " · 样本偏小"}`;
    } else {
      $("#finding2Title").textContent = "还没抓到认错";
      $("#finding2Text").textContent = "这个区间里没有识别到 AI 认错或防御措辞。";
      $("#finding2Note").textContent = "n = 0";
    }

    const models = data.models || [];
    if (models.length) {
      const first = models[0];
      const second = models[1];
      $("#finding3Title").textContent = "我也在榜上";
      $("#finding3Text").textContent =
        `${first.model} 排第 1，每 100 条 ${R.one(first.rate)} 次` +
        (second ? `；${second.model} 排第 2，${R.one(second.rate)} 次` : "") +
        "。别急着下结论，样本不一样。";
      $("#finding3Note").textContent = `见下方气人榜 · 上榜门槛 ${data.min_model_n || 50} 条`;
    } else {
      $("#finding3Title").textContent = "还没有通缉对象";
      $("#finding3Text").textContent = "这个区间还没有模型达到上榜门槛。";
      $("#finding3Note").textContent = `门槛：${data.min_model_n || 50} 条消息`;
    }
  }

  function setKpi(valueId, deltaId, current, previous) {
    $(valueId).textContent = R.num(current);
    const el = $(deltaId);
    const up = "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-[var(--accent-red-soft)] t-red";
    const down = "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-[var(--accent-teal-soft)] t-teal";
    const flat = "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium surface-subtle t-tertiary";
    if (previous === null || previous === undefined) {
      el.className = flat;
      el.textContent = "本区间累计";
      return;
    }
    const delta = current - previous;
    el.className = delta > 0 ? up : delta < 0 ? down : flat;
    el.textContent = delta === 0 ? "→ 与上期持平" : `${delta > 0 ? "↑" : "↓"} ${Math.abs(delta)} 较上期`;
  }

  function renderKpis() {
    const current = data.category_counts || {};
    const previous = data.previous ? data.previous.category_counts || {} : null;
    setKpi("#kpiProfanity", "#kpiProfanityDelta", current.profanity || 0, previous ? previous.profanity || 0 : null);
    setKpi("#kpiDespair", "#kpiDespairDelta", current.despair || 0, previous ? previous.despair || 0 : null);
    setKpi("#kpiRework", "#kpiReworkDelta", current.rework || 0, previous ? previous.rework || 0 : null);
    setKpi(
      "#kpiApology",
      "#kpiApologyDelta",
      (data.transition || {}).n || 0,
      data.previous ? data.previous.apology || 0 : null
    );
  }

  function trendAnnotations(weeks, xAt) {
    const first = new Date(`${weeks[0].week_start}T00:00:00`).getTime();
    const last = new Date(`${weeks[weeks.length - 1].week_start}T00:00:00`).getTime() + 6 * 86400000;
    const candidates = (data.models || [])
      .filter((model) => model.first_seen)
      .map((model) => ({ ...model, time: new Date(model.first_seen).getTime() }))
      .filter((model) => model.time >= first && model.time <= last)
      .sort((a, b) => b.messages - a.messages)
      .map((model) => {
        let index = 0;
        weeks.forEach((week, i) => {
          if (new Date(`${week.week_start}T00:00:00`).getTime() <= model.time) index = i;
        });
        return { ...model, x: xAt(index) };
      });
    const kept = [];
    for (const model of candidates) {
      if (kept.every((item) => Math.abs(item.x - model.x) > 120)) kept.push(model);
      if (kept.length >= 2) break;
    }
    return kept.sort((a, b) => a.x - b.x);
  }

  function renderTrendChart() {
    const container = $("#trendChartContainer");
    if (!container) return;
    const weeks = (data.weekly || []).slice(-12);
    const rates = weeks.map((week) => Number(week.rate) || 0);
    const events = weeks.map((week) => Number(week.events) || 0);
    const messages = weeks.map((week) => Number(week.human_messages) || 0);
    const baseline = Number(data.baseline) || 0;
    $("#trendBaselineLabel").textContent = `灰虚线：个人基线 ${R.one(baseline)}%`;

    $("#trendTableBody").innerHTML = weeks
      .map(
        (week) => `<tr>
          <td class="py-2 pr-4 font-num font-medium">${R.esc((week.week_start || "").slice(5))}</td>
          <td class="py-2 pr-4 t-secondary">${R.num(week.human_messages)}</td>
          <td class="py-2 pr-4 t-secondary">${R.num(week.events)}</td>
          <td class="py-2 text-right font-num font-semibold ${Number(week.rate) >= baseline + 5 ? "t-red" : ""}">${R.one(week.rate)}%</td>
        </tr>`
      )
      .join("");

    if (weeks.length < 2) {
      container.innerHTML = '<p class="text-sm t-tertiary">至少需要两周数据才能画趋势。</p>';
      return;
    }

    const W = Math.max(container.clientWidth, 320);
    const H = container.clientHeight || 300;
    const pad = { top: 34, right: 48, bottom: 32, left: 42 };
    const plotW = W - pad.left - pad.right;
    const plotH = H - pad.top - pad.bottom;
    const yMax = Math.max(30, Math.ceil(Math.max(...rates, 1) / 5) * 5);
    const xAt = (index) => pad.left + (index / (weeks.length - 1)) * plotW;
    const yAt = (value) => pad.top + plotH - (value / yMax) * plotH;
    const points = rates.map((rate, index) => ({ x: xAt(index), y: yAt(rate), rate, index }));

    let line = `M ${points[0].x} ${points[0].y}`;
    for (let index = 0; index < points.length - 1; index += 1) {
      const current = points[index];
      const next = points[index + 1];
      const mid = (current.x + next.x) / 2;
      line += ` C ${mid} ${current.y}, ${mid} ${next.y}, ${next.x} ${next.y}`;
    }
    const area = `${line} L ${points[points.length - 1].x} ${pad.top + plotH} L ${points[0].x} ${pad.top + plotH} Z`;

    const ticks = [];
    for (let value = 0; value <= yMax; value += 5) ticks.push(value);
    const grid = ticks
      .map(
        (tick) => `<line x1="${pad.left}" y1="${yAt(tick)}" x2="${W - pad.right}" y2="${yAt(tick)}" stroke="var(--border-hairline)" stroke-width="1"/>
        <text x="${pad.left - 10}" y="${yAt(tick) + 4}" text-anchor="end" fill="var(--ink-tertiary)" font-size="10">${tick}%</text>`
      )
      .join("");

    const labels = weeks
      .map((week, index) => {
        if (W < 520 && index % 2 !== 0 && index !== weeks.length - 1) return "";
        return `<text x="${xAt(index)}" y="${H - 8}" text-anchor="middle" fill="var(--ink-tertiary)" font-size="10">${R.esc((week.week_start || "").slice(5))}</text>`;
      })
      .join("");

    const baselineY = yAt(baseline);
    const baselineSvg = `<line x1="${pad.left}" y1="${baselineY}" x2="${W - pad.right}" y2="${baselineY}" stroke="var(--ink-secondary)" stroke-width="1.25" stroke-dasharray="4 4" opacity="0.65"/>
      <text x="${pad.left + 6}" y="${baselineY - 6}" fill="var(--ink-secondary)" font-size="10" font-weight="500">基线 ${R.one(baseline)}%</text>`;

    const annotations = trendAnnotations(weeks, xAt)
      .map((model) => {
        const label = `${model.model.length > 12 ? `${model.model.slice(0, 11)}…` : model.model} 首用`;
        return `<line x1="${model.x}" y1="${pad.top}" x2="${model.x}" y2="${pad.top + plotH}" stroke="var(--border-strong)" stroke-width="1.2" stroke-dasharray="3 3"/>
          <text x="${model.x + 5}" y="${pad.top + 11}" fill="var(--ink-secondary)" font-size="10">${R.esc(label)}</text>`;
      })
      .join("");

    const last = points[points.length - 1];
    container.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" class="overflow-visible">
      <defs><linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--accent-red)" stop-opacity="0.22"/>
        <stop offset="100%" stop-color="var(--accent-red)" stop-opacity="0"/>
      </linearGradient></defs>
      ${grid}${baselineSvg}${annotations}
      <path d="${area}" fill="url(#trendGrad)"/>
      <path d="${line}" fill="none" stroke="var(--accent-red)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
      ${labels}
      <circle cx="${last.x}" cy="${last.y}" r="4.5" fill="var(--bg-card)" stroke="var(--accent-red)" stroke-width="2.5"/>
      <text x="${last.x + 10}" y="${last.y + 4}" fill="var(--ink-primary)" font-size="13" font-weight="700">${R.one(last.rate)}%</text>
      <line id="trendCrosshair" x1="0" y1="${pad.top}" x2="0" y2="${pad.top + plotH}" stroke="var(--border-strong)" stroke-width="1" stroke-dasharray="2 2" opacity="0"/>
      <circle id="trendActiveDot" cx="0" cy="0" r="5" fill="var(--accent-red)" stroke="var(--bg-card)" stroke-width="2.5" opacity="0"/>
      <rect id="trendHitArea" x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair"/>
    </svg>`;

    const hitArea = $("#trendHitArea");
    const crosshair = $("#trendCrosshair");
    const activeDot = $("#trendActiveDot");
    const move = (clientX) => {
      const rect = container.getBoundingClientRect();
      const relative = clientX - rect.left - pad.left;
      const index = Math.max(0, Math.min(weeks.length - 1, Math.round((relative / plotW) * (weeks.length - 1))));
      const point = points[index];
      crosshair.setAttribute("x1", point.x);
      crosshair.setAttribute("x2", point.x);
      crosshair.setAttribute("opacity", "1");
      activeDot.setAttribute("cx", point.x);
      activeDot.setAttribute("cy", point.y);
      activeDot.setAttribute("opacity", "1");
      showTooltip(
        `<div style="font-weight:600;margin-bottom:2px;">${R.esc((weeks[index].week_start || "").slice(5))} 当周</div>
        <div>破防率 <b style="color:#FB7185">${R.one(rates[index])}%</b></div>
        <div style="opacity:0.8">破防事件 ${events[index]} · 消息 ${messages[index]}</div>`,
        rect.left + point.x,
        rect.top + point.y
      );
    };
    hitArea.addEventListener("mousemove", (event) => move(event.clientX));
    hitArea.addEventListener("touchmove", (event) => event.touches[0] && move(event.touches[0].clientX), { passive: true });
    hitArea.addEventListener("mouseleave", () => {
      crosshair.setAttribute("opacity", "0");
      activeDot.setAttribute("opacity", "0");
      hideTooltip();
    });
    container.setAttribute("aria-label", `十二周破防率折线图，最近一周 ${R.one(last.rate)}%`);
  }

  function renderLeaderboard() {
    const body = $("#leaderboardBody");
    const models = (data.models || []).slice(0, 4);
    if (!models.length) {
      body.innerHTML = '<p class="py-6 text-sm t-tertiary">还没有达到上榜门槛的模型。</p>';
    } else {
      const scale = Math.max(14, ...models.map((model) => Number(model.ci_high) || 0)) * 1.08;
      let seenClaude = false;
      body.innerHTML = models
        .map((model, index) => {
          const unrecorded = /未记录/.test(model.model);
          const self = !unrecorded && model.source === "claude_code" && !seenClaude;
          if (self) seenClaude = true;
          const first = index === 0;
          const width = (Number(model.rate) / scale) * 100;
          const low = (Number(model.ci_low) / scale) * 100;
          const high = (Number(model.ci_high) / scale) * 100;
          const mark = self
            ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-semibold border border-[var(--accent-red-border)] bg-[var(--accent-red-soft)] t-red leading-none">我</span>'
            : "";
          const sample = model.min_met
            ? ""
            : '<span class="ml-1.5 px-1.5 py-0.5 rounded text-[10px] border border-[var(--border-strong)] t-tertiary">样本不足</span>';
          const accent = first ? "var(--accent-red)" : "var(--ink-secondary)";
          const fill = first ? "var(--accent-red)" : "var(--ink-primary)";
          const triggerClass = first
            ? "bg-[var(--accent-red-soft)] t-red"
            : "surface-subtle t-secondary";
          return `<div class="grid grid-cols-[40px_minmax(160px,1.5fr)_76px_68px_minmax(150px,1.2fr)_72px] gap-4 items-center py-4 border-b border-[var(--border-hairline)] hover:bg-[var(--bg-subtle)] rounded-lg px-1 -mx-1 transition-colors" role="row">
            <span class="font-num text-sm ${first ? "font-bold t-red" : "font-medium t-tertiary"}" role="cell">${R.pad(index + 1)}</span>
            <span role="cell">
              <b class="flex items-center gap-1.5 text-sm font-semibold t-primary">${R.esc(model.model)}${mark}${sample}</b>
              <small class="block text-[11px] t-tertiary mt-0.5">${R.esc(model.source_label || model.source || "")}</small>
            </span>
            <span class="font-num text-sm text-right t-secondary tabular" role="cell">${R.num(model.messages)}</span>
            <span class="font-num text-base ${first ? "font-bold t-red" : "font-semibold t-primary"} text-right tabular" role="cell">${R.one(model.rate)}</span>
            <span class="ci-plot relative h-6 flex items-center pl-2 cursor-pointer" role="cell" data-model="${R.esc(model.model)}" data-rate="${R.one(model.rate)}" data-low="${R.one(model.ci_low)}" data-high="${R.one(model.ci_high)}">
              <span class="relative w-full h-2 rounded-full bg-[var(--bg-muted)]">
                <span class="absolute top-0 left-0 h-full rounded-full" style="width:${width.toFixed(1)}%;background:${fill};opacity:${first ? "0.25" : "0.15"}"></span>
                <span class="absolute top-1/2 -translate-y-1/2 h-[2px]" style="left:${low.toFixed(1)}%;width:${Math.max(0.5, high - low).toFixed(1)}%;background:${accent}"></span>
                <span class="absolute top-1/2 -translate-y-1/2 w-[1.5px] h-2.5" style="left:${low.toFixed(1)}%;background:${accent}"></span>
                <span class="absolute top-1/2 -translate-y-1/2 w-[1.5px] h-2.5" style="left:${high.toFixed(1)}%;background:${accent}"></span>
                <span class="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-2.5 rounded-full bg-[var(--bg-card)] border-2 shadow-sm" style="left:${width.toFixed(1)}%;border-color:${first ? "var(--accent-red)" : "var(--ink-primary)"}"></span>
              </span>
            </span>
            <span class="text-right" role="cell"><span class="inline-flex px-2.5 py-0.5 rounded-full text-[11px] font-medium ${triggerClass}">${R.esc(model.trigger || "—")}</span></span>
          </div>`;
        })
        .join("");
    }

    const hasChatGPT = (data.sources || []).some((source) => source.source === "chatgpt");
    $("#boardNote").innerHTML =
      "模型不是随机分配：任务、项目、时间段都混在一起，排名只说明相关。" +
      (hasChatGPT
        ? '<b class="t-secondary font-medium">ChatGPT 已导入</b>。'
        : '<b class="t-secondary font-medium">ChatGPT 还没导入</b>，导出后会多一行。');
    $$(".ci-plot").forEach((plot) => {
      plot.addEventListener("mouseenter", () => {
        const rect = plot.getBoundingClientRect();
        const name = R.esc(plot.dataset.model || "");
        showTooltip(
          `${name} · 每百条 ${plot.dataset.rate}<br>95% Wilson 区间：${plot.dataset.low} – ${plot.dataset.high}`,
          rect.left + rect.width / 2,
          rect.top
        );
      });
      plot.addEventListener("mouseleave", hideTooltip);
    });
  }

  function renderComposition() {
    const categories = data.categories || [];
    const bar = $("#compositionBar");
    const list = $("#compositionList");
    if (!categories.length) {
      bar.innerHTML = "";
      list.innerHTML = '<p class="text-sm t-tertiary">这个区间没有破防事件。</p>';
      return;
    }
    const max = Math.max(...categories.map((category) => Number(category.percent) || 0), 1);
    const opacities = [85, 60, 40, 25, 15, 10];
    bar.innerHTML = categories
      .map((category, index) => {
        const meta = R.categoryMeta(category.key);
        const style =
          index === 0
            ? "background:var(--accent-red)"
            : `background:var(--ink-primary);opacity:${(opacities[index] || 10) / 100}`;
        return `<div class="h-full" style="width:${Number(category.percent).toFixed(1)}%;${style}" title="${R.esc(`${category.label || meta.label} ${R.one(category.percent)}%`)}"></div>`;
      })
      .join("");
    list.innerHTML = categories
      .map((category, index) => {
        const meta = R.categoryMeta(category.key);
        const first = index === 0;
        return `<div class="grid grid-cols-[92px_minmax(0,1fr)_48px] items-center gap-4 group">
          <span class="${first ? "text-xs font-semibold t-primary" : "text-xs font-medium t-secondary group-hover:t-primary transition-colors"}">${R.esc(category.label || meta.label)}</span>
          <div class="h-2.5 rounded-full bg-[var(--bg-muted)] overflow-hidden">
            <div class="h-full rounded-full transition-all duration-500" style="width:${Math.max(2, (Number(category.percent) / max) * 100).toFixed(1)}%;${first ? "background:var(--accent-red)" : `background:var(--ink-primary);opacity:${(opacities[index] || 10) / 100}`}"></div>
          </div>
          <span class="font-num text-sm ${first ? "font-bold t-red" : "font-semibold t-primary"} text-right tabular">${R.one(category.percent)}%</span>
        </div>`;
      })
      .join("");
  }

  function renderCases() {
    const grid = $("#casesGrid");
    cases = (data.top_cases || []).slice(0, 3);
    $("#casesSub").textContent = `${cases.length} 条原始证据，连同上一轮 AI 干了什么。点开可看完整上下文。`;
    if (!cases.length) {
      grid.innerHTML = '<div class="surface-card rounded-[20px] p-6 text-sm t-tertiary">这个区间没有破防事件，暂时没有证物。</div>';
      return;
    }
    grid.innerHTML = cases
      .map((item, index) => {
        const context = item.prev_assistant_text
          ? `上一轮：${R.esc(R.clip(item.prev_assistant_text, 120))}`
          : item.conversation_title
            ? `会话：${R.esc(item.conversation_title)}`
            : "没有记录上一轮 AI。";
        const tags = (item.categories || [])
          .map((label) => `<span class="px-2 py-0.5 rounded-md text-[11px] font-medium surface-subtle t-secondary">${R.esc(label)}</span>`)
          .join("");
        return `<article class="surface-card rounded-[20px] p-6 flex flex-col justify-between">
          <div>
            <div class="flex items-center justify-between gap-2 text-[11px] font-mono t-tertiary">
              <span class="font-semibold t-red">证据 ${R.pad(index + 1)}</span>
              <span>${R.shortTs(item.ts)}</span>
            </div>
            <div class="mt-1 text-[11px] font-mono t-secondary">${R.esc(item.model || "未记录")}</div>
            <blockquote class="redact-target my-5 font-serif text-[17px] leading-relaxed t-primary">${R.highlight(R.clip(item.excerpt || item.text || "", 160), item.match_terms || [], "quote-mark")}</blockquote>
          </div>
          <div>
            <div class="flex flex-wrap gap-1.5 mb-3.5">${tags}</div>
            <p class="redact-target pt-3.5 border-t border-[var(--border-hairline)] text-xs leading-relaxed t-tertiary m-0 mb-4">${context}</p>
            <button type="button" data-id="${R.esc(item.id)}" class="open-case-btn inline-flex items-center gap-1.5 text-xs font-medium t-primary hover:t-red transition-colors cursor-pointer">
              <span>查看上下文</span>
              <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14m-7-7 7 7-7 7"/></svg>
            </button>
          </div>
        </article>`;
      })
      .join("");
    $$(".open-case-btn", grid).forEach((button) => {
      button.addEventListener("click", () => openCaseModal(button.dataset.id));
    });
  }

  function renderHeatmap() {
    const matrix = data.heatmap || Array.from({ length: 7 }, () => Array(24).fill(0));
    const peak = data.heat_peak;
    const hours = Array.from({ length: 24 }, (_, index) => R.pad(index));
    let html = '<div class="grid grid-cols-[44px_repeat(24,minmax(0,1fr))] gap-1 items-center">';
    html += "<div></div>";
    hours.forEach((hour, index) => {
      html += `<div class="text-center font-num text-[10px] t-tertiary pb-1">${index % 2 === 0 ? hour : ""}</div>`;
    });
    for (let weekday = 0; weekday < 7; weekday += 1) {
      html += `<div class="text-[11px] t-secondary pr-2 text-right">${R.WEEKDAYS[weekday]}</div>`;
      for (let hour = 0; hour < 24; hour += 1) {
        const value = matrix[weekday][hour] || 0;
        const isPeak = peak && peak.weekday === weekday && peak.hour === hour && peak.count > 0;
        html += `<div class="heat-cell aspect-square rounded-[5px] transition-transform duration-150 hover:scale-125 hover:z-10 cursor-pointer" style="background:${R.heatColorSimple(value)};${isPeak ? "box-shadow:0 0 0 2px var(--accent-red),0 0 0 3px var(--bg-subtle);" : ""}" data-day="${R.WEEKDAYS[weekday]}" data-hour="${R.pad(hour)}:00" data-val="${value}" aria-label="${R.WEEKDAYS[weekday]} ${R.pad(hour)}:00，${value} 次破防"></div>`;
      }
    }
    html += "</div>";
    $("#heatmapMatrix").innerHTML = html;
    $$("#heatmapMatrix .heat-cell").forEach((cell) => {
      cell.addEventListener("mouseenter", () => {
        const rect = cell.getBoundingClientRect();
        showTooltip(`<b>${cell.dataset.day} ${cell.dataset.hour}</b><br>${cell.dataset.val} 次破防`, rect.left + rect.width / 2, rect.top);
      });
      cell.addEventListener("mouseleave", hideTooltip);
    });

    if (peak && peak.count) {
      $("#peakText").textContent = `${R.WEEKDAYS[peak.weekday]} ${R.pad(peak.hour)}:00`;
      $("#peakHint").textContent = `，${peak.count} 次。`;
    } else {
      $("#peakText").textContent = "暂无";
      $("#peakHint").textContent = "。";
    }

    const buckets = [
      { name: "凌晨 0–5", from: 0, to: 5 },
      { name: "上午 6–11", from: 6, to: 11 },
      { name: "下午 12–17", from: 12, to: 17 },
      { name: "傍晚 18–21", from: 18, to: 21 },
      { name: "深夜 22–23", from: 22, to: 23 },
    ];
    $("#heatTableBody").innerHTML = buckets
      .map((bucket) => {
        const cells = R.WEEKDAYS.map((_, weekday) => {
          let sum = 0;
          for (let hour = bucket.from; hour <= bucket.to; hour += 1) sum += matrix[weekday][hour] || 0;
          return `<td class="py-2 px-2 text-right t-secondary">${sum}</td>`;
        }).join("");
        return `<tr><td class="py-2 pr-3 font-medium t-primary">${bucket.name}</td>${cells}</tr>`;
      })
      .join("");
  }

  function renderAll() {
    renderMasthead();
    renderHero();
    renderDiagnosis();
    renderKpis();
    renderTrendChart();
    renderLeaderboard();
    renderComposition();
    renderCases();
    renderHeatmap();
  }

  async function openCaseModal(id) {
    const modal = $("#caseModal");
    const body = $("#modalBody");
    $("#modalTitle").textContent = "证据上下文";
    $("#modalSubtitle").textContent = id;
    body.innerHTML = '<p class="text-xs t-tertiary">读取中…</p>';
    modal.classList.add("open");
    modal.setAttribute("aria-hidden", "false");
    $("#closeModalBtn").focus();
    try {
      const item = await R.api("/api/case", { id, context: 3 });
      $("#modalSubtitle").textContent = `${R.shortTs(item.ts)} · ${item.model || "未记录"} · ${item.source_label || ""}`;
      body.innerHTML = (item.context || [])
        .map((turn) => {
          const isUser = turn.role === "user";
          const boxClass = turn.is_focus
            ? "border border-[var(--accent-red-border)] bg-[var(--accent-red-soft)] t-primary"
            : isUser
              ? "surface-subtle t-primary"
              : "bg-[var(--bg-muted)] t-secondary";
          const badge = turn.is_focus ? '<span class="text-[10px] font-semibold t-red ml-2">触发破防</span>' : "";
          return `<div class="rounded-xl p-3.5 text-xs leading-relaxed ${boxClass}">
            <div class="text-[10px] font-mono uppercase tracking-wider t-tertiary mb-1.5">${isUser ? "你" : "AI 回复"}${badge}</div>
            <div>${R.esc(turn.text || "")}</div>
          </div>`;
        })
        .join("");
    } catch (error) {
      body.innerHTML = `<p class="text-xs t-red">读取失败：${R.esc(error.message)}</p>`;
    }
  }

  function closeCaseModal() {
    const modal = $("#caseModal");
    modal.classList.remove("open");
    modal.setAttribute("aria-hidden", "true");
  }

  function bindUi() {
    $$(".theme-toggle-btn").forEach((button) => {
      button.addEventListener("click", () => applyTheme(theme === "dark" ? "light" : "dark"));
    });

    const redactToggle = $("#redactToggle");
    const redactStatus = $("#redactStatus");
    redactToggle.addEventListener("click", () => {
      const on = document.body.classList.toggle("redacted");
      redactToggle.setAttribute("aria-pressed", String(on));
      redactToggle.setAttribute("aria-label", on ? "关闭分享打码" : "分享打码");
      redactToggle.querySelector(".btn-label").textContent = on ? "关闭打码" : "分享打码";
      redactToggle.style.background = on ? "var(--ink-primary)" : "";
      redactToggle.style.color = on ? "var(--bg-card)" : "";
      redactStatus.hidden = !on;
    });

    const tableToggle = $("#trendTableToggle");
    const tableWrap = $("#trendTableWrap");
    tableToggle.addEventListener("click", () => {
      const open = !tableWrap.hidden;
      tableWrap.hidden = open;
      tableToggle.setAttribute("aria-expanded", String(!open));
      tableToggle.textContent = open ? "看数据表" : "收起数据表";
    });

    $("#closeModalBtn").addEventListener("click", closeCaseModal);
    $("#caseModal").addEventListener("click", (event) => {
      if (event.target === $("#caseModal")) closeCaseModal();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeCaseModal();
    });

    const navLinks = $$("nav a");
    const sections = navLinks.map((link) => document.querySelector(link.getAttribute("href"))).filter(Boolean);
    if (sections.length) {
      const setActive = () => {
        const marker = window.scrollY + Math.min(window.innerHeight * 0.35, 240);
        let current = sections[0];
        sections.forEach((section) => {
          if (section.offsetTop <= marker) current = section;
        });
        navLinks.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${current.id}`));
      };
      window.addEventListener("scroll", setActive, { passive: true });
      window.addEventListener("resize", setActive);
      setActive();
    }
    window.addEventListener("resize", () => {
      if (data) renderTrendChart();
    });
  }

  async function init() {
    applyTheme(theme, false);
    bindUi();
    R.initSettings();
    try {
      const payload = await R.loadReport();
      data = payload.data;
      status = payload.status;
      renderAll();
    } catch (error) {
      console.error(error);
      toastError(error.message || String(error));
    }
  }

  init();
})();
