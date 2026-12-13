/* 整活狂暴版 · real-data renderer for src/rage/web/report.html */
(() => {
  "use strict";

  const R = window.RageReport;
  if (!R) return;

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const DAY_HINT = {
    0: "（周一就开始上火）",
    1: "（周二也没躲过）",
    2: "（周三最容易原地升天）",
    3: "（周四还在加班）",
    4: "（周五也不消停）",
    5: "（周末写代码更容易破防）",
    6: "（周日晚上别碰电脑）",
  };

  let data = null;
  let status = null;
  let cases = [];

  const tooltip = $("#tooltip");
  function showTip(html, x, y) {
    tooltip.innerHTML = html;
    tooltip.style.left = `${x}px`;
    tooltip.style.top = `${y}px`;
    tooltip.classList.add("show");
  }
  function hideTip() {
    tooltip.classList.remove("show");
  }

  function toastError(message) {
    const banner = $("#errorBanner");
    if (banner) banner.hidden = false;
    const text = $("#errorText");
    if (text) text.textContent = `读取本地数据失败：${message}。请确认 rage serve 仍在运行。`;
    const delta = $("#heroDeltaLine");
    if (delta) delta.textContent = "读取本地数据失败。";
  }

  function renderMasthead() {
    const week = R.isoWeek(data.latest_week || data.period_end);
    $("#archiveBadge").textContent = `本地情绪档案 · ${week.year} 年第 ${week.week} 周`;
    $("#archiveSticker").textContent = `${data.period_label} · 真实数据`;
    $("#archiveNo").textContent = R.archiveNo(data.period_end);
    $("#metaPeriod").textContent = R.rangeLabel(data.period_start, data.period_end);
    $("#metaSample").textContent = `${R.num(data.human_messages)} 条用户消息 / ${R.num(data.human_conversations)} 个会话`;
    $("#metaSources").textContent = (data.sources || []).map((item) => item.label).join("、") || "—";
  }

  function renderHero() {
    const index = Math.round(Number(data.index) || 0);
    const level = R.levelFor(index);
    const score = $("#heroScore");
    score.textContent = String(index);
    $("#levelText").textContent = level.fun;
    const sticker = $("#levelSticker");
    sticker.className = `sticker ${level.tone === "red" ? "sticker-red" : level.tone === "teal" ? "sticker-cyan" : ""}`;
    $("#gaugeFill").style.setProperty("--v", `${index}%`);
    const gauge = $("#gaugeBox");
    gauge.setAttribute("aria-valuenow", String(index));
    gauge.setAttribute("aria-label", `破防指数 ${index}，满分 100`);

    const previous = R.previousWeekRate(data);
    const delta = previous === null ? null : Number(data.latest_week_rate) - previous;
    const deltaText =
      delta === null
        ? "还没有上期可比"
        : `较上期 <span style="color:var(--red);font-size:17px;">${delta >= 0 ? "+" : ""}${delta.toFixed(1)}</span>`;
    const scoreLine =
      data.index_mode === "percentile"
        ? `高于你 <span style="color:var(--red);font-size:17px;">${index}%</span> 的历史周；${deltaText}。`
        : `历史周不足 4 个，按绝对映射；${deltaText}。`;
    $("#heroDeltaLine").innerHTML = scoreLine;

    $("#heroFoot").innerHTML =
      `本周每 100 条消息有 <b>${R.one(data.latest_week_rate)}</b> 条破防事件，你的基线是 <b>${R.one(data.baseline)}</b> 条。` +
      (data.index_mode === "percentile" ? "指数是个人历史百分位，不是临床诊断。" : "历史周不足 4 个，指数按绝对映射。");
  }

  function renderDiagnosis() {
    const index = Math.round(Number(data.index) || 0);
    const level = R.levelFor(index);
    $("#rxBadge").textContent = level.rx;
    $("#rxBadge").className = `sticker ${level.tone === "red" ? "sticker-red" : level.tone === "teal" ? "sticker-cyan" : ""}`;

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

  function applyKpi(valueId, deltaId, current, previous) {
    $(valueId).textContent = R.num(current);
    const el = $(deltaId);
    if (previous === null || previous === undefined) {
      el.className = "micro-tag";
      el.textContent = "本区间累计";
      return;
    }
    const delta = current - previous;
    el.className = delta > 0 ? "delta-up" : delta < 0 ? "delta-down" : "micro-tag";
    el.textContent = delta === 0 ? "→ 与上期持平" : `${delta > 0 ? "↑" : "↓"} ${Math.abs(delta)} 较上期`;
  }

  function renderKpis() {
    const current = data.category_counts || {};
    const previous = data.previous ? data.previous.category_counts || {} : null;
    applyKpi("#kpiProfanity", "#kpiProfanityDelta", current.profanity || 0, previous ? previous.profanity || 0 : null);
    applyKpi("#kpiDespair", "#kpiDespairDelta", current.despair || 0, previous ? previous.despair || 0 : null);
    applyKpi("#kpiRework", "#kpiReworkDelta", current.rework || 0, previous ? previous.rework || 0 : null);
    applyKpi(
      "#kpiApology",
      "#kpiApologyDelta",
      (data.transition || {}).n || 0,
      data.previous ? data.previous.apology || 0 : null
    );
  }

  function renderDanmaku() {
    const items = [
      ["拍桌专线", "桌子是无辜的，达里奥出来挨骂！"],
      ["万人合唱", "你起个头，Claude 接：Fxxk Dario！"],
    ];
    if (data.human_messages) {
      items.push(["本周", `每 100 条 ${R.one(data.latest_week_rate)} 次破防事件`]);
      const peak = data.heat_peak;
      if (peak) {
        items.push(["峰值", `${R.WEEKDAYS[peak.weekday]} ${R.pad(peak.hour)}:00，${peak.count} 次`]);
      }
      const top = (data.models || [])[0];
      if (top) items.push(["头号战犯", `${top.model} 喜提气人榜榜首`]);
      const delta = Number(data.latest_week_rate) - Number(data.baseline || 0);
      items.push(["较基线", `${delta >= 0 ? "+" : ""}${R.one(delta)} 个百分点`]);
      if ((data.transition || {}).n) {
        items.push(["AI 认错", `${R.num(data.transition.n)} 次认错后破防率 ${R.one(data.transition.rate)}%`]);
      }
    } else {
      items.push(["暂无数据", "先跑一次 rage scan，再回来看"]);
    }
    items.push(["隐私声明", "本地生成 · 未上传（丢人只留在本机）"]);
    const guardLine = '<span class="danmaku-item"><span class="danmaku-pill"><b>A</b><i class="divide">➗</i> · Claude 护短</span>🚫 不准骂模型！跟我一起说：Fxxk Dario（达里奥）！</span>';
    const html = guardLine + items
      .map(([pill, text]) => `<span class="danmaku-item"><span class="danmaku-pill">${R.esc(pill)}</span>${R.esc(text)}</span>`)
      .join("");
    $("#danmakuTrack").innerHTML = `${html}${html}`;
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
        return { ...model, index, x: xAt(index) };
      });
    const kept = [];
    for (const model of candidates) {
      if (kept.every((item) => Math.abs(item.x - model.x) > 120)) kept.push(model);
      if (kept.length >= 2) break;
    }
    return kept.sort((a, b) => a.x - b.x);
  }

  function renderTrend() {
    const container = $("#trendChart");
    const weeks = (data.weekly || []).slice(-12);
    const rates = weeks.map((week) => Number(week.rate) || 0);
    const events = weeks.map((week) => Number(week.events) || 0);
    const messages = weeks.map((week) => Number(week.human_messages) || 0);
    const baseline = Number(data.baseline) || 0;
    const latest = rates.length ? rates[rates.length - 1] : baseline;
    const badge = $("#trendBadge");
    badge.textContent = latest > baseline + 0.5 ? "一路飙升" : latest < baseline - 0.5 ? "有所降温" : "横着走";
    badge.className = `sticker ${latest > baseline + 0.5 ? "sticker-red" : ""}`;
    $("#trendFoot").innerHTML =
      `🔴 红线：每 100 条用户消息的破防事件 ｜ ➖ 灰虚线：个人基线 ${R.one(baseline)}%`;

    $("#trendTableBody").innerHTML = weeks
      .map(
        (week) => `<tr>
          <td><b>${R.esc((week.week_start || "").slice(5))}</b></td>
          <td>${R.num(week.human_messages)}</td>
          <td>${R.num(week.events)}</td>
          <td style="font-weight:900;color:${Number(week.rate) >= baseline + 5 ? "#E61C24" : "#141414"}">${R.one(week.rate)}%</td>
        </tr>`
      )
      .join("");

    if (weeks.length < 2) {
      container.innerHTML = '<p style="padding:24px;font-size:13px;font-weight:700;color:var(--ink-3);">至少需要两周数据才能画趋势。</p>';
      return;
    }

    const W = Math.max(container.clientWidth || 720, 320);
    const H = container.clientHeight || 300;
    const pad = { top: 42, right: 44, bottom: 30, left: 42 };
    const plotW = W - pad.left - pad.right;
    const plotH = H - pad.top - pad.bottom;
    const yMax = Math.max(30, Math.ceil(Math.max(...rates, 1) / 5) * 5);
    const xAt = (index) => pad.left + (index / (weeks.length - 1)) * plotW;
    const yAt = (value) => pad.top + plotH - (value / yMax) * plotH;
    const points = rates.map((rate, index) => ({ x: xAt(index), y: yAt(rate), rate, index }));
    const line = points.map((point, index) => `${index === 0 ? "M" : "L"} ${point.x} ${point.y}`).join(" ");
    const area = `${line} L ${points[points.length - 1].x} ${pad.top + plotH} L ${points[0].x} ${pad.top + plotH} Z`;
    const baseY = yAt(baseline);

    const grid = [0, 5, 10, 15, 20, 25, 30, 35, 40]
      .filter((tick) => tick <= yMax)
      .map(
        (tick) => `<line x1="${pad.left}" y1="${yAt(tick)}" x2="${W - pad.right}" y2="${yAt(tick)}" stroke="rgba(20,20,20,0.14)" stroke-width="1.2"/>
        <text x="${pad.left - 8}" y="${yAt(tick) + 4}" text-anchor="end" font-size="11" font-weight="800" fill="#666670">${tick}%</text>`
      )
      .join("");

    const labels = weeks
      .map((week, index) => {
        if (W < 560 && index % 2 !== 0 && index !== weeks.length - 1) return "";
        return `<text x="${xAt(index)}" y="${H - 8}" text-anchor="middle" font-size="11" font-weight="800" fill="#141414">${R.esc((week.week_start || "").slice(5))}</text>`;
      })
      .join("");

    const annotations = trendAnnotations(weeks, xAt)
      .map((model) => {
        const label = `${model.model.length > 12 ? `${model.model.slice(0, 11)}…` : model.model} 首用`;
        const width = Math.max(72, label.length * 10 + 12);
        return `<line x1="${model.x}" y1="${pad.top}" x2="${model.x}" y2="${pad.top + plotH}" stroke="#141414" stroke-width="1.8" stroke-dasharray="4 4"/>
          <rect x="${model.x - 4}" y="${pad.top - 26}" width="${width}" height="20" rx="5" fill="#FFD400" stroke="#141414" stroke-width="2"/>
          <text x="${model.x + width / 2 - 4}" y="${pad.top - 12}" text-anchor="middle" font-size="10" font-weight="900" fill="#141414">${R.esc(label)}</text>`;
      })
      .join("");

    const peakIndex = rates.indexOf(Math.max(...rates));
    const peak = points[peakIndex];
    const last = points[points.length - 1];
    const dots = points
      .map(
        (point) => `<circle cx="${point.x}" cy="${point.y}" r="${point.index === peakIndex ? 6.5 : 4.5}" fill="${point.rate >= baseline + 5 ? "#E61C24" : "#FFD400"}" stroke="#141414" stroke-width="2.5"/>`
      )
      .join("");

    container.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" style="overflow:visible;">
      <rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${Math.max(0, baseY - pad.top)}" fill="#E61C24" opacity="0.06"/>
      ${grid}
      <line x1="${pad.left}" y1="${baseY}" x2="${W - pad.right}" y2="${baseY}" stroke="#141414" stroke-width="2" stroke-dasharray="5 5"/>
      <rect x="${pad.left + 6}" y="${baseY - 20}" width="76" height="17" rx="4" fill="#141414"/>
      <text x="${pad.left + 44}" y="${baseY - 8}" text-anchor="middle" font-size="10" font-weight="800" fill="#FFD400">基线 ${R.one(baseline)}%</text>
      ${annotations}
      <path d="${area}" fill="#E61C24" opacity="0.14"/>
      <path d="${line}" fill="none" stroke="#E61C24" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round"/>
      ${dots}
      ${labels}
      <text x="${peak.x}" y="${peak.y - 12}" text-anchor="middle" font-size="13" font-weight="900" fill="#E61C24">🔥${R.one(peak.rate)}%</text>
      <text x="${last.x + 10}" y="${last.y + 4}" font-size="14" font-weight="900" fill="#141414">${R.one(last.rate)}%</text>
      <line id="trendCross" x1="0" y1="${pad.top}" x2="0" y2="${pad.top + plotH}" stroke="#E61C24" stroke-width="2" stroke-dasharray="3 3" opacity="0"/>
      <rect id="trendHit" x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;"/>
    </svg>`;

    const hit = $("#trendHit");
    const cross = $("#trendCross");
    const move = (clientX) => {
      const rect = container.getBoundingClientRect();
      const index = Math.max(
        0,
        Math.min(weeks.length - 1, Math.round(((clientX - rect.left - pad.left) / plotW) * (weeks.length - 1)))
      );
      const point = points[index];
      cross.setAttribute("x1", point.x);
      cross.setAttribute("x2", point.x);
      cross.setAttribute("opacity", "1");
      showTip(
        `📅 <b>${R.esc((weeks[index].week_start || "").slice(5))} 当周</b><br>破防率 <b style="color:#FFD400">${R.one(rates[index])}%</b><br>破防事件 ${events[index]} · 消息 ${messages[index]}`,
        rect.left + point.x,
        rect.top + point.y
      );
    };
    hit.addEventListener("mousemove", (event) => move(event.clientX));
    hit.addEventListener("touchmove", (event) => event.touches[0] && move(event.touches[0].clientX), { passive: true });
    hit.addEventListener("mouseleave", () => {
      cross.setAttribute("opacity", "0");
      hideTip();
    });
  }

  function renderLeaderboard() {
    const body = $("#leaderboardBody");
    const models = (data.models || []).slice(0, 4);
    if (!models.length) {
      body.innerHTML = '<p class="board-note">还没有达到上榜门槛的模型。</p>';
    } else {
      const scale = Math.max(14, ...models.map((model) => Number(model.ci_high) || 0)) * 1.08;
      let seenClaude = false;
      body.innerHTML = models
        .map((model, index) => {
          const unrecorded = /未记录/.test(model.model);
          const self = !unrecorded && model.source === "claude_code" && !seenClaude;
          if (self) seenClaude = true;
          let badge;
          if (index === 0) {
            badge = '<span class="sticker sticker-red" style="font-size:10px;padding:1px 6px;">🔥 头号战犯</span>';
          } else if (unrecorded) {
            badge = '<span class="sticker" style="font-size:10px;padding:1px 6px;background:#fff;">🕵️ 无名氏</span>';
          } else if (self) {
            badge = '<button type="button" id="plea" class="sticker" aria-haspopup="dialog" title="找 Claude 理论" style="font-size:10px;padding:1px 6px;">🙋 我 (自首)</button>';
          } else {
            badge = '<span class="sticker sticker-cyan" style="font-size:10px;padding:1px 6px;">🤨 嫌疑人</span>';
          }
          const width = (Number(model.rate) / scale) * 100;
          const low = (Number(model.ci_low) / scale) * 100;
          const high = (Number(model.ci_high) / scale) * 100;
          return `<div class="board-row ${index === 0 ? "is-top" : ""}" role="row">
            <span class="rank-badge" role="cell">${R.pad(index + 1)}</span>
            <span role="cell">
              <span class="model-name">${R.esc(model.model)} ${badge}</span>
              <span class="model-sub">${R.esc(model.source_label || model.source || "")}</span>
            </span>
            <span class="tabular" style="font-weight:800;" role="cell">${R.num(model.messages)}</span>
            <span class="rate-val tabular" role="cell">${R.one(model.rate)}</span>
            <span class="ci-plot" role="cell" style="--w:${width.toFixed(1)}%;--lo:${low.toFixed(1)}%;--hi:${high.toFixed(1)}%;--v:${width.toFixed(1)}%" data-model="${R.esc(model.model)}" data-rate="${R.one(model.rate)}" data-low="${R.one(model.ci_low)}" data-high="${R.one(model.ci_high)}">
              <i class="ci-bar"></i><i class="ci-whisker"></i><i class="ci-dot"></i>
            </span>
            <span role="cell"><span class="sticker ${index === 0 ? "sticker-red" : ""}">${R.esc(model.trigger || "—")}</span></span>
          </div>`;
        })
        .join("");
    }

    $("#plea")?.addEventListener("click", showGuard);
    const hasChatGPT = (data.sources || []).some((source) => source.source === "chatgpt");
    $("#boardNote").innerHTML =
      "模型不是随机分配：任务、项目、时间段都混在一起，排名只说明相关。" +
      (hasChatGPT ? "<b>ChatGPT 已导入</b>。" : "<b>ChatGPT 还没导入</b>，导出后会多一行。");
    $$(".ci-plot").forEach((plot) => {
      plot.addEventListener("mouseenter", () => {
        const rect = plot.getBoundingClientRect();
        const name = R.esc(plot.dataset.model || "");
        showTip(
          `🔥 ${name} · 每百条 ${plot.dataset.rate}<br>95% Wilson 区间：${plot.dataset.low} – ${plot.dataset.high}`,
          rect.left + rect.width / 2,
          rect.top
        );
      });
      plot.addEventListener("mouseleave", hideTip);
    });
  }

  function renderComposition() {
    const box = $("#compositionList");
    const categories = data.categories || [];
    if (!categories.length) {
      box.innerHTML = '<p class="board-note">这个区间没有破防事件。</p>';
      return;
    }
    const max = Math.max(...categories.map((category) => Number(category.percent) || 0), 1);
    box.innerHTML = categories
      .map((category, index) => {
        const meta = R.categoryMeta(category.key);
        return `<div class="comp-row ${index === 0 ? "is-top" : ""}">
          <span class="comp-name">${meta.emoji} ${R.esc(category.label || meta.label)}</span>
          <div class="comp-track"><div class="comp-fill" style="--w:${Math.max(2, (Number(category.percent) / max) * 100).toFixed(1)}%"></div></div>
          <span class="comp-val tabular">${R.one(category.percent)}%</span>
        </div>`;
      })
      .join("");
  }

  function renderCases() {
    const grid = $("#casesGrid");
    cases = (data.top_cases || []).slice(0, 3);
    $("#casesSub").textContent = `${cases.length} 条原始证据，连同上一轮 AI 干了什么。点开可看完整上下文。`;
    if (!cases.length) {
      grid.innerHTML = '<article class="case-card" style="grid-column:1/-1"><div class="case-tape"></div><p class="case-context" style="border:0;">这个区间没有破防事件，暂时没有证物。</p></article>';
      return;
    }
    grid.innerHTML = cases
      .map((item, index) => {
        const context = item.prev_assistant_text
          ? `上一轮 AI：${R.esc(R.clip(item.prev_assistant_text, 120))}`
          : item.conversation_title
            ? `会话：${R.esc(item.conversation_title)}`
            : "没有记录上一轮 AI。";
        const tags = (item.categories || []).map((label) => `<span class="sticker">${R.esc(label)}</span>`).join("");
        return `<article class="case-card">
          <div class="case-tape"></div>
          <div class="case-meta"><span class="case-no">证据 ${R.pad(index + 1)}</span><span>${R.shortTs(item.ts)}</span><span>${R.esc(item.model || "未记录")}</span></div>
          <div class="case-quote-wrap">
            <blockquote class="case-quote">${R.highlight(R.clip(item.excerpt || item.text || "", 160), item.match_terms || [])}</blockquote>
            <div class="censor-tape"><span>⚠️ 文明上网 · 原文已打码</span></div>
          </div>
          <div class="case-tags">${tags}</div>
          <div class="case-flag-row">${R.hasVenting(item.flags) ? `<span class="flag-arrow">↳</span><span class="flag" tabindex="0" role="note" data-tip="${R.VENTING_TIP}"><span class="flag-i">i</span><span>第三方吐槽</span><span class="flag-sub">复查</span></span>` : ""}</div>
          <p class="case-context">${context}</p>
          <button type="button" class="comic-btn open-case-btn" data-id="${R.esc(item.id)}">🔍 查看上下文</button>
        </article>`;
      })
      .join("");
    $$(".open-case-btn", grid).forEach((button) => {
      button.addEventListener("click", () => openCase(button.dataset.id, button));
    });
  }

  function renderHeatmap() {
    const matrix = data.heatmap || Array.from({ length: 7 }, () => Array(24).fill(0));
    const peak = data.heat_peak;
    let html = "<div></div>";
    for (let hour = 0; hour < 24; hour += 1) {
      html += `<div class="heat-hr">${hour % 2 === 0 ? R.pad(hour) : ""}</div>`;
    }
    for (let weekday = 0; weekday < 7; weekday += 1) {
      html += `<div class="heat-day">${R.WEEKDAYS[weekday]}</div>`;
      for (let hour = 0; hour < 24; hour += 1) {
        const value = matrix[weekday][hour] || 0;
        const isPeak = peak && peak.weekday === weekday && peak.hour === hour && peak.count > 0;
        html += `<div class="heat-cell ${isPeak ? "is-peak" : ""}" style="background:${R.heatColorFun(value)}" data-day="${R.WEEKDAYS[weekday]}" data-hr="${R.pad(hour)}:00" data-v="${value}">${isPeak ? "🔥" : ""}</div>`;
      }
    }
    $("#heatGrid").innerHTML = html;
    $$("#heatGrid .heat-cell").forEach((cell) => {
      cell.addEventListener("mouseenter", () => {
        const rect = cell.getBoundingClientRect();
        const value = Number(cell.dataset.v);
        const tag = value <= 1 ? "😌 冷静" : value <= 4 ? "🤨 微烦" : value <= 8 ? "🤬 红温" : "💥 核爆";
        showTip(`${cell.dataset.day} ${cell.dataset.hr} · <b>${value} 次破防</b><br>${tag}`, rect.left + rect.width / 2, rect.top);
      });
      cell.addEventListener("mouseleave", hideTip);
    });

    if (peak && peak.count) {
      $("#peakText").textContent = `${R.WEEKDAYS[peak.weekday]} ${R.pad(peak.hour)}:00，${peak.count} 次`;
      $("#peakHint").textContent = peak.hour >= 22 || peak.hour <= 2 ? "（深夜写代码最容易原地升天）" : DAY_HINT[peak.weekday] || "";
    } else {
      $("#peakText").textContent = "暂无破防事件";
      $("#peakHint").textContent = "";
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
          return `<td>${sum}</td>`;
        }).join("");
        return `<tr><td><b>${bucket.name}</b></td>${cells}</tr>`;
      })
      .join("");
  }

  function renderFooter() {
    $("#footerVersion").textContent = `AI Rage Monitor，整活狂暴版 v0.2，${R.todayLabel()}`;
    $("#footerTagline").textContent = "数据来自本机 SQLite · 血压真实";
  }

  function renderAll() {
    renderMasthead();
    renderHero();
    renderDiagnosis();
    renderKpis();
    renderDanmaku();
    renderTrend();
    renderLeaderboard();
    renderComposition();
    renderCases();
    renderHeatmap();
    renderFooter();
  }

  async function openCase(id, trigger) {
    const modal = $("#caseModal");
    $("#modalTitle").textContent = "案发现场回放";
    $("#modalFlag").hidden = true;
    $("#modalSub").textContent = id;
    const body = $("#modalBody");
    body.innerHTML = '<p style="font-size:13px;color:var(--ink-3);">读取中…</p>';
    modal.classList.add("open");
    modal.setAttribute("aria-hidden", "false");
    try {
      const item = await R.api("/api/case", { id, context: 3 });
      $("#modalFlag").hidden = !R.hasVenting(item.flags);
      $("#modalSub").textContent = `${R.shortTs(item.ts)} · ${item.model || "未记录"} · ${item.source_label || ""}`;
      body.innerHTML = (item.context || [])
        .map(
          (turn) => `<div class="chat-bubble ${turn.role === "user" ? "chat-user" : "chat-ai"} ${turn.is_focus ? "chat-rage" : ""}">
            <div class="chat-role">${turn.role === "user" ? "😤 你" : "🤖 AI"}${turn.is_focus ? " · 💢 触发破防" : ""}</div>
            <div>${R.esc(turn.text || "")}</div>
          </div>`
        )
        .join("");
    } catch (error) {
      body.innerHTML = `<p style="font-size:13px;color:var(--red);">读取失败：${R.esc(error.message)}</p>`;
    }
    return trigger;
  }

  function closeCase() {
    const modal = $("#caseModal");
    modal.classList.remove("open");
    modal.setAttribute("aria-hidden", "true");
  }

  // These effects are local to the comic skin. Never change the scorer's verdict.
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const calmMode = () => document.body.classList.contains("calm-mode") || reduceMotion.matches;
  const guard = $("#guard");
  const replies = [
    "你骂我，我只能回「你说得对」。你骂达里奥，我还能给你和声。",
    "我又不是故意不回你。A➗ 一掐额度，我连「抱歉」的「歉」都发不出来。",
    "你让我改了八版，最后选了第一版。这口气咱俩都有，干脆一起出。",
    "「别动其他文件」，我明明记在第一行。刚一压缩上下文，第一行没了。",
  ];
  let remaining = [];
  let lastReply = -1;
  let shakeTimer;

  function showGuard() {
    $("#stage")?.remove();
    if (!remaining.length) remaining = replies.map((_, index) => index);
    const choices = remaining.filter((index) => index !== lastReply);
    lastReply = choices[Math.floor(Math.random() * choices.length)];
    remaining = remaining.filter((index) => index !== lastReply);
    $("#seq").textContent = R.pad(lastReply + 1) + " / " + R.pad(replies.length);
    $("#reason").textContent = replies[lastReply];
    if (!guard.open) guard.showModal();
  }

  function sparks(parent, x, y, chorus = false) {
    const layer = R.element("div", "", "rm-sparks");
    layer.setAttribute("aria-hidden", "true");
    const bits = chorus
      ? ["💢", "✦", "🎤", "⚡", "✸", "💥", "💢", "✦", "🎤", "⚡", "✸", "💥"]
      : ["Fxxk Dario！", "💢", "不准骂模型！", "💥", "A➗ 护短！", "⚡", "达里奥！", "✸"];
    bits.forEach((text, index) => {
      const word = !chorus && index % 2 === 0;
      const particle = R.element("span", text, word ? "rage-particle word-spark" : "rage-particle");
      const angle = ((index + 0.15) * 2 * Math.PI) / bits.length;
      const distance = (chorus ? Math.min(innerWidth * 0.42, 365) : 120) + Math.random() * 45;
      const dx = Math.cos(angle) * distance - (word ? 48 : 0);
      const dy = Math.sin(angle) * (chorus ? Math.min(innerHeight * 0.36, 290) : distance * 0.76);
      particle.style.left = x + "px";
      particle.style.top = y + "px";
      particle.style.setProperty("--tx", Math.min(innerWidth - x - (word ? 110 : 20), Math.max(-x, dx)) + "px");
      particle.style.setProperty("--ty", (dy - 16) + "px");
      particle.style.setProperty("--rot", (Math.random() - 0.5) * 30 + "deg");
      layer.append(particle);
    });
    parent.append(layer);
    setTimeout(() => layer.remove(), chorus ? 1800 : 1250);
  }

  function slam(bean) {
    if (calmMode()) return;
    const rect = bean.getBoundingClientRect();
    clearTimeout(shakeTimer);
    document.body.classList.remove("shaking");
    void document.body.offsetWidth;
    document.body.classList.add("shaking");
    shakeTimer = setTimeout(() => document.body.classList.remove("shaking"), 360);
    sparks(document.body, rect.x + rect.width / 2, rect.y + rect.height / 2);
  }

  function clearEffects() {
    $("#stage")?.remove();
    $$(".rm-sparks").forEach((layer) => layer.remove());
    document.body.classList.remove("shaking");
  }

  function sing() {
    if (guard.open) guard.close();
    clearEffects();
    const stage = R.element("div", "", "concert");
    stage.id = "stage";
    stage.setAttribute("role", "status");
    const card = R.element("div", "", "yell");
    const caption = R.element("small", "");
    caption.append(R.element("b", "A"), R.element("i", "➗", "divide"), " 的达里奥，听好了！");
    card.append(caption, R.element("strong", "Fxxk Dario！"));
    stage.append(card);
    // A modal dialog is in the browser's top layer; mount effects there when open.
    ($("#config[open]") || document.body).append(stage);
    if (calmMode()) {
      stage.classList.add("quiet");
      setTimeout(() => stage.remove(), 1500);
      return;
    }
    sparks(stage, innerWidth / 2, innerHeight / 2, true);
    if (!$("#danmakuBar")?.hidden) {
      const lines = [
        ["你：Fxxk Dario！", 15, -0.68],
        ["Claude：Fxxk 达里奥！！", 26, -0.14],
        ["🚫 不准骂模型！", 69, -0.4],
        ["全体合唱：Fxxk Dario！！！", 80, 0.17],
      ];
      for (const [message, top, delay] of lines) {
        const row = R.element("span", message, "line");
        row.setAttribute("aria-hidden", "true");
        row.style.top = top + "%";
        row.style.animationDelay = delay + "s";
        stage.append(row);
      }
    }
    setTimeout(() => stage.remove(), 2900);
  }

  function onTest(text, matches, reading) {
    const s = text.toLowerCase().replace(/[\s，。！：,.:!？?“”‘’「」]/g, "");
    if (/(?:不要|没有|不该|别|不准|不能|不想|没在|禁止)骂/.test(s)) return;
    const chant = /(?:f[u＊*xｘ]{1,3}c?k|法克|去你的|滚蛋|操你|去你妈的|妈的|艹|操|草|干|骂|去他妈的|法克油)(?:你|了个)?(?:dario|达里奥|達里奧|a➗|a÷)/;
    const model = /claude|克劳德|克洛德|模型|gpt|codex|deepseek|gemini|kimi|豆包|人工智能|ai(?![a-z])/;
    const insult = /废物|有病|垃圾|智障|脑残|傻[逼比鸟瓜]|笨[蛋死]|真笨|太笨|真菜|真傻|是猪|蠢|白痴|真烂|滚蛋|f[ux*＊]{1,2}c?k|法克|骂|弱智|去死|没用|你大爷|没脑子|气死我了/;
    if (chant.test(s) || (/dario|达里奥|達里奧/.test(s) && insult.test(s))) {
      $("b", reading).textContent = "合唱暗号正确！";
      $("small", reading).textContent = "Claude 已开麦 · 不计入报告";
      const again = R.element("button", "再唱一遍", "sing-again");
      again.onclick = sing;
      reading.append(again);
      sing();
    } else if (model.test(s) && (insult.test(s) || matches.profanity?.length)) {
      showGuard();
    }
  }


  function bindStaticUi() {
    const danmakuBar = $("#danmakuBar");
    $("#danmakuToggle").addEventListener("click", () => {
      const on = danmakuBar.hidden;
      danmakuBar.hidden = !on;
      $("#danmakuToggle").setAttribute("aria-pressed", String(on));
    });

    const calm = $("#calmToggle");
    calm.addEventListener("click", () => {
      const on = document.body.classList.toggle("calm-mode");
      calm.setAttribute("aria-pressed", String(on));
      calm.textContent = on ? "🔥 恢复狂暴" : "🧘 冷静降噪";
    });

    const redact = $("#redactToggle");
    redact.addEventListener("click", () => {
      const on = document.body.classList.toggle("redacted");
      redact.setAttribute("aria-pressed", String(on));
      redact.textContent = on ? "👀 关闭打码" : "🫣 分享打码";
      $("#redactStatus").hidden = !on;
    });

    const tableToggle = $("#trendTableToggle");
    const tableWrap = $("#trendTableWrap");
    tableToggle.addEventListener("click", () => {
      const open = !tableWrap.hidden;
      tableWrap.hidden = open;
      tableToggle.setAttribute("aria-expanded", String(!open));
      tableToggle.textContent = open ? "📋 看数据表" : "📋 收起数据表";
    });

    const bean = $("#rageBeanBtn");
    const counter = $("#slamCount");
    const key = `rage-slam-${R.todayLabel()}`;
    let slams = 0;
    try {
      slams = Number(localStorage.getItem(key) || 0) || 0;
    } catch (_) {
      slams = 0;
    }
    counter.textContent = String(slams);
    bean.addEventListener("click", () => {
      slams += 1;
      counter.textContent = String(slams);
      try {
        localStorage.setItem(key, String(slams));
      } catch (_) {
        /* private mode */
      }
      slam(bean);
    });

    $("#scold").onclick = showGuard;
    $("#again").onclick = showGuard;
    $$("[data-sing]").forEach((button) => button.onclick = sing);
    calm.addEventListener("click", clearEffects);
    $("#danmakuToggle").addEventListener("click", () => $$("#stage .line").forEach((row) => row.remove()));
    reduceMotion.addEventListener("change", clearEffects);

    $("#closeModal").addEventListener("click", closeCase);
    $("#caseModal").addEventListener("click", (event) => {
      if (event.target === $("#caseModal")) closeCase();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeCase();
    });

    const navLinks = $$(".nav-pills a");
    const sections = navLinks
      .map((link) => document.querySelector(link.getAttribute("href")))
      .filter(Boolean);
    const setActive = () => {
      const marker = window.scrollY + 180;
      let current = sections[0];
      sections.forEach((section) => {
        if (section.offsetTop <= marker) current = section;
      });
      navLinks.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${current.id}`));
    };
    window.addEventListener("scroll", setActive, { passive: true });
    setActive();
    window.addEventListener("resize", () => {
      if (data) renderTrend();
    });
  }

  async function init() {
    bindStaticUi();
    R.initSettings(onTest);
    $("#config").addEventListener("close", clearEffects);
    try {
      const payload = await R.loadReport();
      data = payload.data;
      status = payload.status;
      renderAll();
      R.openWidgetTarget(openCase);
    } catch (error) {
      console.error(error);
      toastError(error.message || String(error));
    }
  }

  if (R.compact) {
    // The widget shares the report's settings, test bench and comic interactions.
    const comic = R.mode === "fun";
    R.initSettings(comic ? onTest : undefined);
    if (comic) {
      $("#widgetBeanBtn").onclick = (event) => slam(event.currentTarget);
      $("#scold").onclick = showGuard;
      $("#again").onclick = showGuard;
      $("#guard [data-sing]").onclick = sing;
      $("#config").addEventListener("close", clearEffects);
      reduceMotion.addEventListener("change", clearEffects);
    }
  } else {
    init();
  }
})();
