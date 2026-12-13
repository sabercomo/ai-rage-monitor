/* Compact panel: shared report preferences and live data, native window actions. */
(() => {
  "use strict";

  const R = window.RageReport;
  if (!R) return; // Navigating to the saved skin.
  const $ = (selector, root = document) => root.querySelector(selector);
  const mac = window.webkit?.messageHandlers?.rage;
  const tauri = window.__TAURI__?.event;
  const pinned = R.params.get("pinned") === "1";
  const moods = [...document.querySelectorAll(".widget-mood-btn")];
  const scan = $("#widgetScanTime");
  let summary;
  let previewTimer;

  function bridge(action, extra = {}) {
    const payload = { action, ...extra };
    if (mac) mac.postMessage(payload);
    else tauri?.emit("rage-action", payload);
  }

  function reportUrl(extra = {}) {
    const query = new URLSearchParams({ token: R.token, style: R.mode, ...extra });
    return "/report?" + query;
  }

  function renderScore(preview) {
    const index = preview ? Number(preview.dataset.moodScore) : Math.round(summary.index);
    const level = R.levelFor(index).simple;
    $(".hero-title").textContent = preview ? "档位预览" : "破防指数";
    $("#widgetLevelBadge").textContent = preview ? preview.dataset.moodBadge : level;
    $("#widgetScoreVal").textContent = index;
    $("#needle").style.setProperty("--bearing", (index * 1.8 - 90) + "deg");
    moods.forEach((button) => {
      const selected = R.levelFor(Number(button.dataset.moodScore)).simple === level;
      button.classList.toggle("active", selected);
      button.setAttribute("aria-pressed", String(selected));
    });

    const sub = $("#widgetScoreSub");
    if (preview) {
      sub.textContent = "预览中 · 即将恢复";
      return;
    }
    const delta = summary.delta_rate;
    sub.replaceChildren();
    if (summary.index_mode === "percentile") {
      sub.append("高于你 ", R.element("b", index + "%", "t-red"), " 的历史周 · ");
    } else {
      sub.append("历史周不足 4 个，按绝对映射 · ");
    }
    if (delta == null) sub.append("暂无上期对照");
    else sub.append("较上期 ", R.element("b", (delta >= 0 ? "+" : "") + R.one(delta), "t-red"));
  }

  function renderSummary(data, status) {
    summary = data;
    clearTimeout(previewTimer);
    const { week } = R.isoWeek(data.latest_week || data.period_end);
    $("#brandWeek").textContent = "本周 · 第 " + week + " 周";
    renderScore();
    const stats = document.querySelectorAll(".kpis .font-num");
    stats[0].textContent = data.today_events;
    stats[1].textContent = "+" + data.last_hour_events;
    stats[2].textContent = Math.round(data.latest_week_rate);
    const points = data.sparkline || [];
    const max = Math.max(1, ...points);
    $(".kpis path").setAttribute("d", points.map((value, i) => {
      const x = 2 + i * 60 / Math.max(1, points.length - 1);
      return (i ? "L" : "M") + x + " " + (22 - value * 20 / max);
    }).join(" "));

    const models = data.models || [];
    const scale = Math.max(1, ...models.map((model) => model.rate));
    document.querySelectorAll(".board-list > div").forEach((row, i) => {
      const model = models[i];
      row.hidden = !model;
      if (!model) return;
      $(".font-mono", row).textContent = model.min_met ? R.pad(i + 1) : "—";
      $(".font-semibold", row).textContent = (model.model || "未记录") + (model.min_met ? "" : "（样本不足）");
      $(".font-num", row).textContent = R.one(model.rate);
      $(".h-full", row).style.width = model.rate / scale * 100 + "%";
      row.title = model.model + " · n=" + model.messages + " · 95% 区间 " +
        R.one(model.ci_low) + "–" + R.one(model.ci_high);
    });

    const latest = data.latest_case;
    $("#caseTime").textContent = latest ? R.shortTs(latest.ts) : "";
    $(".redact-target").textContent = latest?.excerpt || latest?.text || "暂无破防记录";
    $("#caseSource").textContent = latest ? [latest.model, latest.source_label].filter(Boolean).join(" · ") : "";
    const link = $("#caseLink");
    link.hidden = !latest;
    if (latest) link.href = reportUrl({ case: latest.id });
    else link.removeAttribute("href");
    const last = status.last_scan;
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
  async function refresh() {
    try {
      const [data, status] = await Promise.all([
        R.api("/api/summary", { period: "7d", top_cases: 5, compact: 1 }),
        R.api("/api/status"),
      ]);
      renderSummary(data, status);
    } catch (error) {
      if (!summary) $("#widgetScoreSub").textContent = "未能读取本地数据";
      scan.textContent = "读取失败";
      console.error(error);
    }
  }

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
  $("#quitApp").hidden = !pinned;
  if (pinned) $("#quitApp").onclick = () => bridge("quit");
  $("#widgetCloseBtn").onclick = () => bridge(tauri && pinned ? "unpin" : "close");

  if (pinned && mac) {
    const bar = $("#widgetDragBar");
    let last;
    bar.onpointerdown = (event) => {
      if (event.button || event.target.closest("button")) return;
      last = event;
      bar.setPointerCapture(event.pointerId);
    };
    bar.onpointermove = (event) => {
      if (!last) return;
      bridge("drag", { dx: event.screenX - last.screenX, dy: event.screenY - last.screenY });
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
