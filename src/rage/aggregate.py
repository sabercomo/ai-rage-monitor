from __future__ import annotations

import json
import math
import sqlite3
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .text import parse_iso, shorten

SOURCE_LABELS = {
    "claude_code": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "qoder": "Qoder",
    "deepseek_harness": "DeepSeek Harness",
    "pi": "Pi",
    "gemini_cli": "Gemini CLI",
    "opencode": "OpenCode",
    "claude_ai": "Claude.ai",
    "chatgpt": "ChatGPT",
    "magpie": "Magpie",
}
CANONICAL_SOURCE_ORDER = tuple(SOURCE_LABELS)


def wilson(events: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    p = events / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denom
    return max(0.0, (center - margin) * 100), min(100.0, (center + margin) * 100)


def _rate(events: int, total: int) -> float:
    return (events / total * 100.0) if total else 0.0


_EXCERPT_PRIORITY = ("profanity", "rework", "despair", "doubt", "repeat", "punctuation")


def _case_excerpt(text: str, matches: dict[str, list[str]], limit: int = 220) -> str:
    if not text:
        return ""
    for key in _EXCERPT_PRIORITY:
        for term in matches.get(key, []):
            if term.startswith("similarity:") or term == "ALL_CAPS":
                continue
            index = text.find(term)
            if index < 0:
                continue
            start = max(0, index - 60)
            end = min(len(text), index + 160)
            excerpt = text[start:end].strip()
            if start > 0:
                excerpt = "…" + excerpt
            if end < len(text):
                excerpt = excerpt + "…"
            return shorten(excerpt, limit)
    return shorten(text, limit)


def _case_match_terms(matches: dict[str, list[str]], limit: int = 12) -> list[str]:
    terms: list[str] = []
    for values in matches.values():
        for term in values:
            if not term or term == "ALL_CAPS" or term.startswith("similarity:"):
                continue
            if len(term) < 2 or term in terms:
                continue
            terms.append(term)
            if len(terms) >= limit:
                return terms
    return terms


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["dt"] = parse_iso(data.get("ts"))
    try:
        data["categories_dict"] = json.loads(data.get("categories") or "{}")
    except json.JSONDecodeError:
        data["categories_dict"] = {}
    try:
        data["matches_dict"] = json.loads(data.get("matches") or "{}")
    except json.JSONDecodeError:
        data["matches_dict"] = {}
    try:
        data["flags_list"] = json.loads(data.get("flags") or "[]")
    except json.JSONDecodeError:
        data["flags_list"] = []
    return data


def _normalize_sources(
    source: str | None,
    sources: list[str] | tuple[str, ...] | None,
) -> list[str] | None:
    raw: list[str] = []
    if sources:
        for item in sources:
            for part in str(item).split(","):
                clean = part.strip().lower().replace("-", "_")
                if clean and clean != "all" and clean not in raw:
                    raw.append(clean)
    elif source:
        for part in str(source).split(","):
            clean = part.strip().lower().replace("-", "_")
            if clean and clean != "all" and clean not in raw:
                raw.append(clean)
    return raw or None


def _parse_iso_date(value: str | None, field: str) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"日期格式错误（{field}，应为 YYYY-MM-DD）：{text}") from exc


def _format_short_date(d: date) -> str:
    return f"{d.month:02d}/{d.day:02d}"


def _build_adaptive_series(
    period_rows: list[dict[str, Any]],
    start_d: date | None,
    end_d: date | None,
    span_days: int,
) -> tuple[str, list[dict[str, Any]]]:
    if start_d is None or end_d is None:
        return "日", []

    buckets: dict[str, dict[str, Any]] = {}
    if span_days <= 1:
        unit = "小时"
        iso = start_d.isoformat()
        prefix = _format_short_date(start_d)
        for hour in range(24):
            key = f"{hour:02d}:00"
            buckets[key] = {
                "key": key,
                "label": f"{prefix} {key}",
                "iso": iso,
                "human_messages": 0,
                "events": 0,
                "cats": [0, 0, 0, 0],
            }
        for row in period_rows:
            local_dt = row.get("local_dt")
            if local_dt is None:
                continue
            b = buckets[f"{local_dt.hour:02d}:00"]
            b["human_messages"] += 1
            if row.get("is_event"):
                b["events"] += 1
            cats = row["categories_dict"]
            if "profanity" in cats:
                b["cats"][0] += 1
            if "despair" in cats:
                b["cats"][1] += 1
            if "rework" in cats:
                b["cats"][2] += 1
            if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive"):
                b["cats"][3] += 1
    elif span_days <= 31:
        unit = "日"
        for offset in range(span_days):
            cur_d = start_d + timedelta(days=offset)
            iso = cur_d.isoformat()
            lbl = _format_short_date(cur_d)
            buckets[iso] = {
                "key": lbl,
                "label": lbl,
                "iso": iso,
                "human_messages": 0,
                "events": 0,
                "cats": [0, 0, 0, 0],
            }
        for row in period_rows:
            d = row.get("local_date")
            if d is None:
                continue
            b = buckets.get(d.isoformat())
            if b is None:
                continue
            b["human_messages"] += 1
            if row.get("is_event"):
                b["events"] += 1
            cats = row["categories_dict"]
            if "profanity" in cats:
                b["cats"][0] += 1
            if "despair" in cats:
                b["cats"][1] += 1
            if "rework" in cats:
                b["cats"][2] += 1
            if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive"):
                b["cats"][3] += 1
    elif span_days <= 120:
        unit = "周"
        cur_d = start_d
        while cur_d <= end_d:
            mon = cur_d - timedelta(days=cur_d.weekday())
            mon_iso = mon.isoformat()
            if mon_iso not in buckets:
                lbl = _format_short_date(mon)
                buckets[mon_iso] = {
                    "key": lbl,
                    "label": f"{lbl} 周",
                    "iso": mon_iso,
                    "human_messages": 0,
                    "events": 0,
                    "cats": [0, 0, 0, 0],
                }
            cur_d += timedelta(days=1)
        for row in period_rows:
            d = row.get("local_date")
            if d is None:
                continue
            mon_iso = (d - timedelta(days=d.weekday())).isoformat()
            b = buckets.get(mon_iso)
            if b is None:
                continue
            b["human_messages"] += 1
            if row.get("is_event"):
                b["events"] += 1
            cats = row["categories_dict"]
            if "profanity" in cats:
                b["cats"][0] += 1
            if "despair" in cats:
                b["cats"][1] += 1
            if "rework" in cats:
                b["cats"][2] += 1
            if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive"):
                b["cats"][3] += 1
    else:
        unit = "月"
        year, month = start_d.year, start_d.month
        while (year, month) <= (end_d.year, end_d.month):
            ym = f"{year:04d}-{month:02d}"
            key = f"{year:04d}/{month:02d}"
            buckets[ym] = {
                "key": key,
                "label": key,
                "iso": ym,
                "human_messages": 0,
                "events": 0,
                "cats": [0, 0, 0, 0],
            }
            if month == 12:
                year += 1
                month = 1
            else:
                month += 1
        for row in period_rows:
            d = row.get("local_date")
            if d is None:
                continue
            ym = f"{d.year:04d}-{d.month:02d}"
            b = buckets.get(ym)
            if b is None:
                continue
            b["human_messages"] += 1
            if row.get("is_event"):
                b["events"] += 1
            cats = row["categories_dict"]
            if "profanity" in cats:
                b["cats"][0] += 1
            if "despair" in cats:
                b["cats"][1] += 1
            if "rework" in cats:
                b["cats"][2] += 1
            if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive"):
                b["cats"][3] += 1

    series = []
    for entry in buckets.values():
        entry["rate"] = _rate(entry["events"], entry["human_messages"])
        series.append(entry)
    return unit, series


def summary(
    conn: sqlite3.Connection,
    *,
    days: int | None = None,
    source: str | None = None,
    sources: list[str] | tuple[str, ...] | None = None,
    range_key: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    labels: dict[str, str] | None = None,
    min_model_n: int = 50,
    top_n: int = 5,
    now: datetime | None = None,
) -> dict[str, Any]:
    labels = labels or {}
    selected_sources = _normalize_sources(source, sources)
    sql = """
        SELECT m.id, m.ts, m.week_start,
               COALESCE(NULLIF(m.prev_assistant_model, ''), m.model) AS model, m.source, m.text,
               m.conversation_id, m.prev_assistant_text, m.prev_assistant_model,
               c.title AS conversation_title, c.project,
               s.score, s.raw, s.is_event, s.categories, s.matches, s.flags,
               s.prev_assistant_apology, s.prev_assistant_defensive
        FROM messages m
        JOIN scores s ON s.message_id = m.id
        JOIN conversations c ON c.id = m.conversation_id
        WHERE m.role = 'user'
    """
    now = now or datetime.now(timezone.utc)
    local_now = now.astimezone()
    local_tz = local_now.tzinfo
    local_today = local_now.date()

    all_rows: list[dict[str, Any]] = []
    for raw_row in conn.execute(sql).fetchall():
        item = _row_to_dict(raw_row)
        dt = item["dt"]
        if dt is not None:
            ldt = dt.astimezone(local_tz)
            item["local_dt"] = ldt
            item["local_date"] = ldt.date()
        else:
            item["local_dt"] = None
            item["local_date"] = None
        all_rows.append(item)

    if selected_sources:
        source_set = set(selected_sources)
        rows = [row for row in all_rows if row.get("source") in source_set]
    else:
        rows = all_rows

    all_dates = [row["local_date"] for row in all_rows if row["local_date"] is not None]
    earliest_date_obj = min(all_dates) if all_dates else local_today
    latest_date_obj = max(all_dates) if all_dates else local_today

    # Resolve calendar or legacy rolling bounds.
    parsed_from = _parse_iso_date(date_from, "from")
    parsed_to = _parse_iso_date(date_to, "to")
    calendar_mode = bool(parsed_from or parsed_to or range_key)
    is_all = False
    start_d: date | None = None
    end_d: date | None = None
    span_days = 0
    resolved_range_key = "all"
    period_label = "全部"

    if parsed_from or parsed_to:
        start_d = parsed_from or parsed_to
        end_d = parsed_to or parsed_from
        assert start_d is not None and end_d is not None
        if start_d > end_d:
            raise ValueError("结束日期不能早于开始日期。")
        span_days = (end_d - start_d).days + 1
        resolved_range_key = "custom"
        if range_key == "today" and start_d == end_d == local_today:
            resolved_range_key = "today"
            period_label = "今日"
        elif span_days == 1:
            period_label = _format_short_date(start_d)
        else:
            period_label = f"{_format_short_date(start_d)}–{_format_short_date(end_d)}"
        period_days_out: int | None = span_days
    elif range_key is not None:
        rk = str(range_key).strip().lower()
        if rk in {"all", "0"}:
            is_all = True
            resolved_range_key = "all"
            period_label = "全部"
            start_d = earliest_date_obj if all_dates else None
            end_d = max(latest_date_obj, local_today) if all_dates else None
            span_days = (end_d - start_d).days + 1 if (start_d and end_d) else 0
            period_days_out = None
        elif rk in {"today", "1d", "1"}:
            start_d = local_today
            end_d = local_today
            span_days = 1
            resolved_range_key = "today"
            period_label = "今日"
            period_days_out = 1
        else:
            raw_num = rk[:-1] if rk.endswith("d") else rk
            if not raw_num.isdigit() or int(raw_num) < 1:
                raise ValueError(f"无法识别的周期：{range_key}")
            span_days = int(raw_num)
            end_d = local_today
            start_d = local_today - timedelta(days=span_days - 1)
            resolved_range_key = f"{span_days}d"
            period_label = f"近 {span_days} 天"
            period_days_out = span_days
    else:
        # Legacy rolling-window mode: keeps existing days=None / days=N callers 100% compatible.
        period_days_out = days
        if days is None:
            is_all = True
            resolved_range_key = "all"
            period_label = "全部"
            start_d = earliest_date_obj if all_dates else None
            end_d = latest_date_obj if all_dates else None
            span_days = (end_d - start_d).days + 1 if (start_d and end_d) else 0
        else:
            span_days = max(1, int(days))
            end_d = local_today
            start_d = local_today - timedelta(days=span_days - 1)
            resolved_range_key = "today" if span_days == 1 else f"{span_days}d"
            period_label = f"最近 {days} 天"

    def _in_period(row: dict[str, Any]) -> bool:
        if is_all:
            return True
        if calendar_mode:
            d = row.get("local_date")
            return d is not None and start_d is not None and end_d is not None and start_d <= d <= end_d
        assert days is not None
        cutoff = now - timedelta(days=days)
        return row["dt"] is not None and row["dt"] >= cutoff

    period_rows = [row for row in rows if _in_period(row)]

    # Per-source counts in the active date window (ignoring active source filter).
    all_source_keys: list[str] = []
    present_keys = {row.get("source") or "unknown" for row in all_rows}
    for key in CANONICAL_SOURCE_ORDER:
        if key in present_keys:
            all_source_keys.append(key)
    for key in sorted(present_keys - set(all_source_keys)):
        all_source_keys.append(key)
    all_source_counts: dict[str, dict[str, int]] = {
        key: {"messages": 0, "events": 0} for key in all_source_keys
    }
    for row in all_rows:
        if not _in_period(row):
            continue
        key = row.get("source") or "unknown"
        entry = all_source_counts.setdefault(key, {"messages": 0, "events": 0})
        entry["messages"] += 1
        entry["events"] += int(row.get("is_event") or 0)
    all_sources_in_period = [
        {
            "source": key,
            "label": SOURCE_LABELS.get(key, key),
            "messages": all_source_counts[key]["messages"],
            "events": all_source_counts[key]["events"],
            "rate": _rate(all_source_counts[key]["events"], all_source_counts[key]["messages"]),
        }
        for key in all_source_keys
    ]

    period_start = min((row["ts"] for row in period_rows if row.get("ts")), default=None)
    period_end = max((row["ts"] for row in period_rows if row.get("ts")), default=None)
    human_conversations = len(
        {row.get("conversation_id") for row in period_rows if row.get("conversation_id")}
    )

    period_category_counts: Counter[str] = Counter()
    for row in period_rows:
        for key in row["categories_dict"]:
            period_category_counts[key] += 1

    previous: dict[str, Any] | None = None
    if not is_all and span_days >= 1:
        if calendar_mode and start_d is not None:
            prev_end = start_d - timedelta(days=1)
            prev_start = start_d - timedelta(days=span_days)
            previous_rows = [
                row
                for row in rows
                if row["local_date"] is not None and prev_start <= row["local_date"] <= prev_end
            ]
        else:
            assert days is not None
            current_cutoff = now - timedelta(days=days)
            previous_cutoff = now - timedelta(days=days * 2)
            previous_rows = [
                row
                for row in rows
                if row["dt"] is not None and previous_cutoff <= row["dt"] < current_cutoff
            ]
        previous_events = sum(1 for row in previous_rows if row.get("is_event"))
        previous_categories: Counter[str] = Counter()
        for row in previous_rows:
            for key in row["categories_dict"]:
                previous_categories[key] += 1
        previous = {
            "human_messages": len(previous_rows),
            "events": previous_events,
            "rate": _rate(previous_events, len(previous_rows)),
            "category_counts": dict(previous_categories),
            "apology": sum(
                1
                for row in previous_rows
                if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive")
            ),
        }

    heatmap = [[0 for _ in range(24)] for _ in range(7)]
    hourly_24 = [0 for _ in range(24)]
    for row in period_rows:
        local = row.get("local_dt")
        if local is None or not row.get("is_event"):
            continue
        heatmap[local.weekday()][local.hour] += 1
        hourly_24[local.hour] += 1
    heat_peak: dict[str, int] | None = None
    for weekday in range(7):
        for hour in range(24):
            count = heatmap[weekday][hour]
            if count and (heat_peak is None or count > heat_peak["count"]):
                heat_peak = {"weekday": weekday, "hour": hour, "count": count}

    # Weekly series uses all available history for selected sources, so the index is personal.
    weekly_map: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "events": 0})
    for row in rows:
        week = row.get("week_start")
        if not week:
            continue
        weekly_map[week]["total"] += 1
        weekly_map[week]["events"] += int(row.get("is_event") or 0)
    weekly = [
        {
            "week_start": week,
            "human_messages": values["total"],
            "events": values["events"],
            "rate": _rate(values["events"], values["total"]),
        }
        for week, values in sorted(weekly_map.items())
    ]
    valid_weeks = [week for week in weekly if week["human_messages"] >= 5]

    period_weeks = {row.get("week_start") for row in period_rows if row.get("week_start")}
    latest_week = max(period_weeks) if period_weeks else (weekly[-1]["week_start"] if weekly else None)
    latest_week_row = next((week for week in weekly if week["week_start"] == latest_week), None)
    latest_rate = latest_week_row["rate"] if latest_week_row else 0.0
    # "Higher than" means strictly higher than completed comparison weeks.
    # Do not count this week itself or give an all-zero history an index of 100.
    history = [week for week in valid_weeks if latest_week and week["week_start"] < latest_week]
    all_src_events = sum(1 for row in rows if row.get("is_event"))
    all_time_rate = _rate(all_src_events, len(rows))
    baseline = statistics.median([week["rate"] for week in history]) if history else all_time_rate
    period_valid_weeks = [
        week
        for week in weekly
        if week["week_start"] in period_weeks and week["human_messages"] >= 5
    ]
    worst_week = (
        max(period_valid_weeks, key=lambda week: (week["rate"], week["events"]))
        if period_valid_weeks
        else None
    )

    if len(history) >= 4:
        index = 100.0 * sum(week["rate"] < latest_rate for week in history) / len(history)
        index_mode = "percentile"
    else:
        index = 100.0 * (1.0 - math.exp(-latest_rate / 13.0)) if latest_rate > 0 else 0.0
        index_mode = "absolute"

    total = len(period_rows)
    events = sum(1 for row in period_rows if row.get("is_event"))
    period_rate = _rate(events, total)

    # Honest period-matched percentile index across equal-length earlier windows.
    src_dates = [row["local_date"] for row in rows if row["local_date"] is not None]
    src_earliest_d = min(src_dates) if src_dates else None
    comparable_periods = 0
    lower_periods = 0
    period_index: float | None = None
    if is_all:
        period_index_mode = "empty" if total == 0 else ("small_sample" if total < 5 else "all")
    elif total == 0:
        period_index_mode = "empty"
    elif total < 5:
        period_index_mode = "small_sample"
    elif start_d is not None and span_days >= 1 and src_earliest_d is not None:
        hist_buckets: dict[int, list[int]] = {}
        for row in rows:
            d = row.get("local_date")
            if d is None or d >= start_d:
                continue
            delta_days = (start_d - d).days
            step = (delta_days - 1) // span_days + 1
            bucket_start = start_d - timedelta(days=step * span_days)
            if bucket_start < src_earliest_d:
                continue
            bucket = hist_buckets.setdefault(step, [0, 0])
            bucket[0] += 1
            bucket[1] += int(row.get("is_event") or 0)
        valid_hist = [b for b in hist_buckets.values() if b[0] >= 5]
        comparable_periods = len(valid_hist)
        lower_periods = sum(1 for (m_cnt, e_cnt) in valid_hist if _rate(e_cnt, m_cnt) < period_rate)
        if comparable_periods >= 4:
            period_index = round(100.0 * lower_periods / comparable_periods, 1)
            period_index_mode = "percentile"
        else:
            period_index_mode = "insufficient_history"
    else:
        period_index_mode = "insufficient_history"

    series_unit, series = _build_adaptive_series(period_rows, start_d, end_d, span_days)

    first_seen_map: dict[str, str] = {}
    for row in rows:
        if not row.get("ts"):
            continue
        source_label = SOURCE_LABELS.get(row.get("source"), row.get("source"))
        model = row.get("model") or f"未记录（{source_label}）"
        seen = first_seen_map.get(model)
        if seen is None or row["ts"] < seen:
            first_seen_map[model] = row["ts"]

    model_map: dict[str, dict[str, Any]] = {}
    for row in period_rows:
        source_label = SOURCE_LABELS.get(row.get("source"), row.get("source"))
        model = row.get("model") or f"未记录（{source_label}）"
        entry = model_map.setdefault(
            model,
            {
                "model": model,
                "source": row.get("source"),
                "source_label": source_label,
                "messages": 0,
                "events": 0,
                "category_counts": Counter(),
            },
        )
        entry["messages"] += 1
        entry["events"] += int(row.get("is_event") or 0)
        for key in row["categories_dict"]:
            entry["category_counts"][key] += 1
    models = []
    for entry in model_map.values():
        low, high = wilson(entry["events"], entry["messages"])
        trigger_key = entry["category_counts"].most_common(1)
        models.append(
            {
                "model": entry["model"],
                "source": entry["source"],
                "source_label": SOURCE_LABELS.get(entry["source"], entry["source"]),
                "messages": entry["messages"],
                "events": entry["events"],
                "rate": _rate(entry["events"], entry["messages"]),
                "ci_low": low,
                "ci_high": high,
                "trigger": labels.get(trigger_key[0][0], trigger_key[0][0]) if trigger_key else None,
                "min_met": entry["messages"] >= min_model_n,
                "first_seen": first_seen_map.get(entry["model"]),
            }
        )
    models.sort(key=lambda item: (item["rate"], item["messages"]), reverse=True)
    eligible_models = [item for item in models if item["min_met"]]
    small_models = sorted(
        [item for item in models if not item["min_met"] and item["messages"] >= 3],
        key=lambda item: (item["messages"], item["rate"]),
        reverse=True,
    )
    if len(eligible_models) >= 2:
        shown_models = eligible_models
    elif eligible_models:
        shown_models = eligible_models + small_models[: max(0, 5 - len(eligible_models))]
    else:
        shown_models = small_models[:5] if small_models else models[:5]
    for item in shown_models:
        item["shown"] = True

    source_map: dict[str, dict[str, int]] = defaultdict(lambda: {"messages": 0, "events": 0})
    for row in period_rows:
        entry = source_map[row.get("source") or "unknown"]
        entry["messages"] += 1
        entry["events"] += int(row.get("is_event") or 0)
    sources_out = [
        {
            "source": key,
            "label": SOURCE_LABELS.get(key, key),
            "messages": value["messages"],
            "events": value["events"],
            "rate": _rate(value["events"], value["messages"]),
        }
        for key, value in sorted(source_map.items(), key=lambda item: -item[1]["messages"])
    ]

    category_counter: Counter[str] = Counter()
    for row in period_rows:
        if not row.get("is_event"):
            continue
        for key in row["categories_dict"]:
            category_counter[key] += 1
    category_total = sum(category_counter.values())
    categories = [
        {
            "key": key,
            "label": labels.get(key, key),
            "events": count,
            "percent": (count / category_total * 100.0) if category_total else 0.0,
        }
        for key, count in category_counter.most_common()
    ]

    def _serialize_case(row: dict[str, Any]) -> dict[str, Any]:
        category_labels = [labels.get(key, key) for key in row["categories_dict"]]
        return {
            "id": row["id"],
            "ts": row["ts"],
            "model": row.get("model"),
            "source": row.get("source"),
            "source_label": SOURCE_LABELS.get(row.get("source"), row.get("source")),
            "score": row.get("score"),
            "categories": category_labels,
            "category_keys": list(row["categories_dict"]),
            "flags": row.get("flags_list") or [],
            "text": row.get("text"),
            "excerpt": _case_excerpt(row.get("text") or "", row.get("matches_dict") or {}),
            "match_terms": _case_match_terms(row.get("matches_dict") or {}),
            "conversation_title": row.get("conversation_title"),
            "project": row.get("project"),
            "prev_assistant_text": shorten(row.get("prev_assistant_text"), 320),
        }

    event_rows = [row for row in period_rows if row.get("is_event")]
    top_cases = [
        _serialize_case(row)
        for row in sorted(event_rows, key=lambda item: item.get("score") or 0, reverse=True)[:top_n]
    ]
    latest_event_row = max(event_rows, key=lambda item: item.get("ts") or "", default=None)
    latest_period_case = _serialize_case(latest_event_row) if latest_event_row else None

    flagged = [
        row
        for row in period_rows
        if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive")
    ]
    flagged_events = sum(1 for row in flagged if row.get("is_event"))
    base_rate = period_rate
    after_rate = _rate(flagged_events, len(flagged))
    transition = {
        "n": len(flagged),
        "events": flagged_events,
        "rate": after_rate,
        "baseline": base_rate,
        "lift_pct": ((after_rate / base_rate - 1.0) * 100.0) if base_rate > 0 else None,
        "reliable": len(flagged) >= 30,
    }

    return {
        "generated_at": now.isoformat(),
        "period_days": period_days_out,
        "period_days_span": span_days,
        "period_label": period_label,
        "range_key": resolved_range_key,
        "date_from": start_d.isoformat() if start_d else None,
        "date_to": end_d.isoformat() if end_d else None,
        "earliest_date": earliest_date_obj.isoformat() if all_dates else None,
        "latest_date": latest_date_obj.isoformat() if all_dates else None,
        "source": selected_sources[0] if (selected_sources and len(selected_sources) == 1) else None,
        "selected_sources": selected_sources,
        "period_start": period_start,
        "period_end": period_end,
        "human_messages": total,
        "human_conversations": human_conversations,
        "events": events,
        "rate": period_rate,
        "all_time_rate": all_time_rate,
        "category_counts": dict(period_category_counts),
        "previous": previous,
        "heatmap": heatmap,
        "hourly_24": hourly_24,
        "heat_peak": heat_peak,
        "worst_week": worst_week,
        "index": round(index, 1),
        "index_mode": index_mode,
        "period_index": period_index,
        "period_index_mode": period_index_mode,
        "comparable_periods": comparable_periods,
        "lower_periods": lower_periods,
        "latest_week": latest_week,
        "latest_week_rate": latest_rate,
        "baseline": baseline,
        "weeks_available": len(valid_weeks),
        "weekly": weekly,
        "series_unit": series_unit,
        "series": series,
        "models": shown_models,
        "formal_model_count": len(eligible_models),
        "sources": sources_out,
        "all_sources_in_period": all_sources_in_period,
        "categories": categories,
        "top_cases": top_cases,
        "latest_case": latest_period_case,
        "transition": transition,
        "min_model_n": min_model_n,
    }
