/* Compact panel: shared report preferences, time/source filtering, live data, native window actions. */
(() => {
  "use strict";

  const R = window.RageReport;
  if (!R) return; // Navigating to the saved skin.
  const $ = (selector, root = document) => root.querySelector(selector);
  const mac = window.webkit?.messageHandlers?.rage;
  const tauri = window.__TAURI__?.event;
  const pinned = R.params.get("pinned") === "1";
  const moods = [...document.querySelectorAll(".widget-mood-btn")];
  const beans = document.querySelectorAll("[data-widget-bean]");
  const scan = $("#widgetScanTime");
  let summary;
  let previewTimer;
  let fetchSeq = 0;

  function bridge(action, extra = {}) {
    const payload = { action, ...extra };
    if (mac) mac.postMessage(payload);
    else tauri?.emit("rage-action", payload);
  }

  function reportUrl(extra = {}) {
    return R.reportUrlFor(R.mode, { _path: "/report", pinned: null, ...extra });
  }

  function renderScore(preview) {
    const m = R.evaluateMetric(summary);
    const previewScore = preview ? Number(preview.dataset.moodScore) : null;
    const index = preview ? previewScore : m.index;
    const lvl = index !== null ? R.levelFor(index).simple : null;

    $(".hero-title").textContent = preview ? "档位预览" : m.shortLabel;
    const badge = $("#widgetLevelBadge");
    badge.textContent = preview ? preview.dataset.moodBadge : (index !== null ? m.badgeCompact : m.badge);
    badge.classList.toggle("scNeutral", index === null && !preview);

    $("#widgetScoreVal").textContent = preview ? String(previewScore) : m.value;
    const unitEl = $("#widgetScoreUnit");
    if (unitEl) unitEl.textContent = preview ? "/100" : (m.unit === "/ 100" ? "/100" : m.unit);

    const gauge = $("#widgetGauge");
    if (gauge) gauge.style.visibility = index === null ? "hidden" : "visible";
    $("#needle")?.style.setProperty("--bearing", `${(index || 0) * 1.8 - 90}deg`);

    let beanFace = "Neutral";
    moods.forEach((button, i) => {
      const selected = index !== null && R.levelFor(Number(button.dataset.moodScore)).simple === lvl;
      button.classList.toggle("active", selected);
      button.setAttribute("aria-pressed", String(selected));
      if (selected) beanFace = i + 1;
    });
    // A known zero count can still be too small a sample for the index.
    if (!preview && summary.human_messages > 0 && summary.events === 0) beanFace = 1;
    beans.forEach((bean) => bean.setAttribute("href", `#widgetBean${beanFace}`));

    const sub = $("#widgetScoreSub");
    sub.textContent = preview ? "档位预览 · 即将恢复" : m.brief;
  }

  function renderSummary(data, status) {
    summary = data;
    clearTimeout(previewTimer);
    R.hideDataTip();
    R.syncFilterTriggers(data);

    // Top brand subtitle: glanceable active period + source
    const bw = $("#brandWeek");
    if (bw) {
      const periodName = data.period_label || R.PRESET_MAP[data.range_key]?.name || "近 7 天";
      const allSrc = R.isAllSourcesSelected();
      const selectedArr = R.filterState.selectedSources ? [...R.filterState.selectedSources] : [];
      const srcTag = allSrc
        ? (data.date_from && data.date_to ? R.formatDateRange(data.date_from, data.date_to).replaceAll(" ", "") : "")
        : (selectedArr.length === 1
            ? (R.SOURCE_LABELS[selectedArr[0]] || selectedArr[0])
            : `${selectedArr.length} 个来源`);
      bw.textContent = srcTag ? `${periodName} · ${srcTag}` : periodName;
      bw.classList.toggle("is-filtered", !allSrc || R.filterState.range === "custom");
      const fullSources = allSrc ? "全部来源" : selectedArr.map((id) => R.SOURCE_LABELS[id] || id).join("、");
      bw.title = `${periodName}（${R.formatDateRange(data.date_from, data.date_to, true)}）· ${fullSources}`;
    }

    renderScore();

    // Dynamic truthful mini KPIs
    const isToday = Number(data.period_days_span) === 1 && data.date_from === R.todayLabel();
    const kpi0Val = $("#wKpi0Val");
    const kpi0Lbl = $("#wKpi0Lbl");
    const kpi1Val = $("#wKpi1Val");
    const kpi1Lbl = $("#wKpi1Lbl");
    const kpi2Val = $("#wKpi2Val");
    const kpi2Lbl = $("#wKpi2Lbl");
    if (kpi0Val) {
      kpi0Val.textContent = R.num(data.events);
      kpi0Lbl.textContent = isToday ? "今日破防" : "区间破防";
      kpi1Val.textContent = isToday ? `+${R.num(data.last_hour_events)}` : R.num(data.human_messages);
      kpi1Lbl.textContent = isToday ? "最近 1 小时" : "消息数";
      kpi2Val.textContent = data.human_messages ? `${R.one(data.rate)}%` : "—";
      kpi2Lbl.textContent = "每百条";
    }

    const points = Array.isArray(data.sparkline) && data.sparkline.length
      ? data.sparkline
      : (data.series || []).map((s) => Number(s.events) || 0);
    const max = Math.max(1, ...points);
    const sparkPath = $("#wSparkPath") || $(".kpis path");
    if (sparkPath && points.length) {
      sparkPath.setAttribute("d", points.map((value, i) => {
        const x = 2 + (i * 60) / Math.max(1, points.length - 1);
        return `${i ? "L" : "M"}${x.toFixed(1)} ${(22 - (value * 20) / max).toFixed(1)}`;
      }).join(" "));
    }

    const models = data.models || [];
    const scale = Math.max(1, ...models.map((model) => Number(model.rate) || 0));
    document.querySelectorAll(".board-list > div").forEach((row, i) => {
      const model = models[i];
      row.hidden = !model;
      if (!model) return;
      $(".font-mono", row).textContent = model.min_met ? R.pad(i + 1) : "·";
      $(".font-semibold", row).textContent = (model.model || "未记录") + (model.min_met ? "" : "（小样本）");
      $(".font-num", row).textContent = R.one(model.rate);
      $(".h-full", row).style.width = `${Math.max(4, (Number(model.rate) / scale) * 100).toFixed(1)}%`;
      row.title = `${model.model} · n=${model.messages} · 95% 区间 ${R.one(model.ci_low)}–${R.one(model.ci_high)}%`;
    });
    const noModels = $("#noModels");
    if (noModels) noModels.hidden = models.length > 0;

    const latest = data.latest_case;
    $("#caseTime").textContent = latest ? R.shortTs(latest.ts) : "";
    const caseEl = $("#wCaseText") || $(".redact-target");
    if (caseEl) caseEl.textContent = latest?.excerpt || latest?.text || "当前区间暂无破防记录。";
    $("#caseSource").textContent = latest ? [latest.model, latest.source_label].filter(Boolean).join(" · ") : "";
    const link = $("#caseLink");
    link.hidden = !latest;
    if (latest) link.href = reportUrl({ case: latest.id });
    else link.removeAttribute("href");

    $("#fullReportLink").href = reportUrl();
    $("#widgetLeader").href = reportUrl({ view: "leaderboard" });

    const last = status?.last_scan;
    scan.textContent = last ? "本地 · " + relativeTime(last.finished_at || last.started_at) + " 扫描" : "尚未扫描";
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

  // The initial SSE event may arrive while the saved range is still loading.
  const initialPrefs = R.loadServerPrefs();
  async function refresh() {
    const seq = ++fetchSeq;
    try {
      await initialPrefs;
      if (seq !== fetchSeq) return;
      const [data, status] = await Promise.all([
        R.api("/api/summary", R.summaryQuery({ compact: 1, top_cases: 5 })),
        R.api("/api/status").catch(() => null),
      ]);
      if (seq !== fetchSeq) return;
      renderSummary(data, status);
    } catch (error) {
      if (seq !== fetchSeq) return;
      if (!summary) $("#widgetScoreSub").textContent = "未能读取本地数据";
      scan.textContent = "读取失败";
      console.error(error);
    }
  }

  R.mountFilterBar(refresh);
  $("#fullReportLink").href = reportUrl();
  $("#widgetLeader").href = reportUrl({ view: "leaderboard" });
  if (mac || tauri) {
    $("#desktopWidget").addEventListener("click", (event) => {
      const link = event.target.closest('a[href^="/report?"]');
      if (!link) return;
      event.preventDefault();
      bridge("openReport", { url: link.href });
    });
  }

  $("#widgetPinLabel").textContent = pinned ? (tauri ? "已置顶" : "已置顶 · 跨桌面") : "自由悬浮 · 未置顶";
  $("#widgetPinMainBtn span").textContent = pinned ? "取消固定" : "固定到桌面";
  $("#widgetPinMainBtn").setAttribute("aria-pressed", String(pinned));
  $("#widgetPinMainBtn").onclick = () => bridge(pinned ? "unpin" : "pin");
  $("#quitApp").hidden = false;
  $("#quitApp").onclick = () => bridge("quit");
  $("#widgetCloseBtn").onclick = () => bridge(tauri && pinned ? "unpin" : "close");

  if (tauri || (pinned && mac)) {
    const bar = $("#widgetDragBar");
    let last;
    bar.onpointerdown = (event) => {
      if (event.button || event.target.closest("button")) return;
      last = event;
      bar.setPointerCapture(event.pointerId);
    };
    bar.onpointermove = (event) => {
      if (!last) return;
      bridge("drag", { pinned, dx: event.screenX - last.screenX, dy: event.screenY - last.screenY });
      last = event;
    };
    bar.onlostpointercapture = () => { last = null; };
  }

  for (const button of moods) {
    button.onclick = () => {
      if (!summary) return;
      clearTimeout(previewTimer);
      renderScore(button);
      previewTimer = setTimeout(() => renderScore(), 1800);
    };
  }
  $("#widgetRefreshBtn").onclick = async ({ currentTarget: button }) => {
    button.disabled = true;
    button.classList.add("busy");
    scan.textContent = "正在扫描…";
    try {
      await R.request("/api/scan", { method: "POST" });
      await refresh();
    } catch (error) {
      scan.textContent = "扫描失败";
      console.error(error);
    } finally {
      button.classList.remove("busy");
      button.disabled = false;
    }
  };

  refresh();
  setInterval(refresh, 30000);
  if (window.EventSource && !R.params.has("nosse")) {
    const stream = new EventSource("/events?token=" + encodeURIComponent(R.token));
    stream.addEventListener("summary", refresh);
  }
})();
