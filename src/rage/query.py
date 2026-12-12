"""Read-only queries shared by the CLI, MCP server and desktop shells."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .aggregate import SOURCE_LABELS, summary as build_summary
from .text import redact, shorten

DEFAULT_SEARCH_LIMIT = 20


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    try:
        data["categories"] = json.loads(data.get("categories") or "{}")
    except json.JSONDecodeError:
        data["categories"] = {}
    try:
        data["matches"] = json.loads(data.get("matches") or "{}")
    except json.JSONDecodeError:
        data["matches"] = {}
    try:
        data["flags"] = json.loads(data.get("flags") or "[]")
    except json.JSONDecodeError:
        data["flags"] = []
    return data


def _excerpt(text: str | None, terms: list[str], limit: int = 220) -> str:
    if not text:
        return ""
    lowered = text
    for term in terms:
        index = lowered.find(term)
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


def search(
    conn: sqlite3.Connection,
    query: str,
    *,
    source: str | None = None,
    days: int | None = None,
    events_only: bool = False,
    limit: int = DEFAULT_SEARCH_LIMIT,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    terms = [term for term in query.split() if term]
    if not terms:
        return []
    sql = """
        SELECT m.id, m.ts, m.source, m.model, m.project, m.text, m.role,
               c.title AS conversation_title,
               s.score, s.raw, s.is_event, s.categories, s.matches, s.flags
        FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        LEFT JOIN scores s ON s.message_id = m.id
        WHERE m.role = 'user'
    """
    params: list[Any] = []
    if source:
        sql += " AND m.source = ?"
        params.append(source)
    if days is not None:
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
        sql += " AND m.ts >= ?"
        params.append(cutoff.isoformat())
    if events_only:
        sql += " AND s.is_event = 1"
    for term in terms[:6]:
        sql += " AND m.text LIKE ? ESCAPE '\\'"
        params.append(_like(term))
    sql += """
        ORDER BY COALESCE(s.is_event, 0) DESC, COALESCE(s.score, 0) DESC,
                 COALESCE(m.ts, '') DESC
        LIMIT ?
    """
    params.append(max(1, min(limit, 200)))
    results = []
    for row in conn.execute(sql, params).fetchall():
        item = _row_dict(row)
        item["source_label"] = SOURCE_LABELS.get(item.get("source"), item.get("source"))
        item["excerpt"] = _excerpt(item.get("text"), terms)
        item.pop("text", None)
        results.append(item)
    return results


def resolve_message_id(conn: sqlite3.Connection, message_id: str) -> str | None:
    exact = conn.execute("SELECT id FROM messages WHERE id = ?", (message_id,)).fetchone()
    if exact:
        return str(exact["id"])
    row = conn.execute(
        "SELECT id FROM messages WHERE id LIKE ? ORDER BY COALESCE(ts, '') DESC LIMIT 1",
        (f"%{message_id}",),
    ).fetchone()
    return str(row["id"]) if row else None


def get_case(
    conn: sqlite3.Connection,
    message_id: str,
    *,
    context: int = 3,
    redact_text: bool = False,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    resolved = resolve_message_id(conn, message_id)
    if not resolved:
        return None
    row = conn.execute(
        """
        SELECT m.id, m.conversation_id, m.ts, m.week_start, m.source, m.model,
               m.project, m.text, m.prev_assistant_text, m.prev_assistant_model,
               c.title AS conversation_title,
               s.score, s.raw, s.is_event, s.categories, s.matches, s.flags,
               s.lexicon_version, s.score_version
        FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        LEFT JOIN scores s ON s.message_id = m.id
        WHERE m.id = ?
        """,
        (resolved,),
    ).fetchone()
    if not row:
        return None
    case = _row_dict(row)
    case["source_label"] = SOURCE_LABELS.get(case.get("source"), case.get("source"))

    siblings = conn.execute(
        """
        SELECT id, ts, role, text, model
        FROM messages WHERE conversation_id = ?
        ORDER BY COALESCE(ts, ''), rowid
        """,
        (case["conversation_id"],),
    ).fetchall()
    index = next((i for i, item in enumerate(siblings) if item["id"] == resolved), None)
    window: list[dict[str, Any]] = []
    if index is not None:
        start = max(0, index - max(0, context))
        end = min(len(siblings), index + max(0, context) + 1)
        for item in siblings[start:end]:
            text = item["text"] or ""
            if redact_text:
                text = redact(text)
            window.append(
                {
                    "id": item["id"],
                    "ts": item["ts"],
                    "role": item["role"],
                    "model": item["model"],
                    "is_focus": item["id"] == resolved,
                    "text": shorten(text, 1200),
                }
            )
    if redact_text:
        case["text"] = redact(case.get("text") or "")
        case["prev_assistant_text"] = redact(case.get("prev_assistant_text") or "")
    case["context"] = window
    return case


def explain(
    conn: sqlite3.Connection,
    message_id: str,
    *,
    labels: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    labels = labels or {}
    resolved = resolve_message_id(conn, message_id)
    if not resolved:
        return None
    row = conn.execute(
        """
        SELECT m.id, m.ts, m.source, m.model, m.text,
               s.score, s.raw, s.is_event, s.categories, s.matches, s.flags,
               s.lexicon_version, s.score_version
        FROM messages m LEFT JOIN scores s ON s.message_id = m.id
        WHERE m.id = ?
        """,
        (resolved,),
    ).fetchone()
    if not row:
        return None
    data = _row_dict(row)
    data["source_label"] = SOURCE_LABELS.get(data.get("source"), data.get("source"))
    data["categories"] = [
        {
            "key": key,
            "label": labels.get(key, key),
            "weight": weight,
            "matches": data["matches"].get(key, []),
        }
        for key, weight in data["categories"].items()
    ]
    data.pop("matches", None)
    data["text_excerpt"] = shorten(data.get("text"), 300)
    data.pop("text", None)
    return data


def leaderboard(
    conn: sqlite3.Connection,
    *,
    days: int | None = None,
    source: str | None = None,
    min_model_n: int = 50,
    labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    data = build_summary(
        conn,
        days=days,
        source=source,
        labels=labels,
        min_model_n=min_model_n,
        top_n=0,
    )
    return {
        "period": data["period_label"],
        "models": data["models"],
        "sources": data["sources"],
        "human_messages": data["human_messages"],
        "events": data["events"],
        "rate": data["rate"],
        "min_model_n": data["min_model_n"],
    }
