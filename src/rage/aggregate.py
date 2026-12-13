from __future__ import annotations

import json
import math
import sqlite3
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from .text import parse_iso, shorten

SOURCE_LABELS = {
    "claude_code": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "claude_ai": "Claude.ai",
    "chatgpt": "ChatGPT",
    "magpie": "Magpie",
}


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


def summary(
    conn: sqlite3.Connection,
    *,
    days: int | None = None,
    source: str | None = None,
    labels: dict[str, str] | None = None,
    min_model_n: int = 50,
    top_n: int = 5,
    now: datetime | None = None,
) -> dict[str, Any]:
    labels = labels or {}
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
    params: tuple[Any, ...] = ()
    if source:
        sql += " AND m.source = ?"
        params = (source,)
    rows = [_row_to_dict(row) for row in conn.execute(sql, params).fetchall()]

    now = now or datetime.now(timezone.utc)
    if days is not None:
        cutoff = now - timedelta(days=days)
        period_rows = [row for row in rows if row["dt"] is not None and row["dt"] >= cutoff]
    else:
        period_rows = rows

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
    if days is not None:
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
    for row in period_rows:
        if row["dt"] is None or not row.get("is_event"):
            continue
        local = row["dt"].astimezone()
        heatmap[local.weekday()][local.hour] += 1
    heat_peak: dict[str, int] | None = None
    for weekday in range(7):
        for hour in range(24):
            count = heatmap[weekday][hour]
            if count and (heat_peak is None or count > heat_peak["count"]):
                heat_peak = {"weekday": weekday, "hour": hour, "count": count}

    # Weekly series uses all available history, so the index is personal.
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
    baseline = statistics.median([week["rate"] for week in history]) if history else 0.0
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
    shown_models = eligible_models if eligible_models else models[:5]
    for item in shown_models:
        item["shown"] = True

    source_map: dict[str, dict[str, int]] = defaultdict(lambda: {"messages": 0, "events": 0})
    for row in period_rows:
        entry = source_map[row.get("source") or "unknown"]
        entry["messages"] += 1
        entry["events"] += int(row.get("is_event") or 0)
    sources = [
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

    top_cases = []
    event_rows = [row for row in period_rows if row.get("is_event")]
    for row in sorted(event_rows, key=lambda item: item.get("score") or 0, reverse=True)[:top_n]:
        category_labels = [labels.get(key, key) for key in row["categories_dict"]]
        top_cases.append(
            {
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
        )

    flagged = [
        row
        for row in period_rows
        if row.get("prev_assistant_apology") or row.get("prev_assistant_defensive")
    ]
    flagged_events = sum(1 for row in flagged if row.get("is_event"))
    base_rate = _rate(events, total)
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
        "period_days": days,
        "period_label": "全部" if days is None else f"最近 {days} 天",
        "source": source,
        "period_start": period_start,
        "period_end": period_end,
        "human_messages": total,
        "human_conversations": human_conversations,
        "events": events,
        "rate": _rate(events, total),
        "category_counts": dict(period_category_counts),
        "previous": previous,
        "heatmap": heatmap,
        "heat_peak": heat_peak,
        "worst_week": worst_week,
        "index": round(index, 1),
        "index_mode": index_mode,
        "latest_week": latest_week,
        "latest_week_rate": latest_rate,
        "baseline": baseline,
        "weeks_available": len(valid_weeks),
        "weekly": weekly,
        "models": shown_models,
        "sources": sources,
        "categories": categories,
        "top_cases": top_cases,
        "transition": transition,
        "min_model_n": min_model_n,
    }
