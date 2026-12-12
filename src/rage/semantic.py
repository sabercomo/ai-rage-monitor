"""Local search by similarity.

Two modes, both local:

1. If ``RAGE_EMBED_URL`` and ``RAGE_EMBED_MODEL`` point at an OpenAI-compatible
   embedding endpoint (Ollama, Magpie's local /v1/embeddings, ...), build
   vectors with ``rage index`` and search by cosine distance.
2. Otherwise fall back to Chinese bigram + English word coverage. It is not a
   learned embedding, but it is deterministic, dependency-free and runs over
   the local SQLite rows.
"""

from __future__ import annotations

import http.client
import json
import math
import os
import re
import sqlite3
from array import array
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from urllib.parse import urlsplit

from .aggregate import SOURCE_LABELS
from .text import shorten, strip_tags

_CJK_RUN = re.compile(r"[一-鿿]+")
_ASCII_WORD = re.compile(r"[a-z0-9_]+")
_STOP = set("的了是我你他她它在和就不也都还又吗呢吧啊呀哦很把被给让")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS embeddings (
    message_id TEXT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def embedding_config() -> dict[str, str] | None:
    url = (os.environ.get("RAGE_EMBED_URL") or "").strip()
    model = (os.environ.get("RAGE_EMBED_MODEL") or "").strip()
    if not url or not model:
        return None
    return {
        "url": url,
        "model": model,
        "key": (os.environ.get("RAGE_EMBED_KEY") or "").strip(),
    }


def tokens(text: str) -> list[str]:
    lowered = (text or "").lower()
    result: list[str] = []
    for run in _CJK_RUN.findall(lowered):
        if len(run) == 1:
            result.append(run)
            continue
        result.extend(run[index : index + 2] for index in range(len(run) - 1))
        result.extend(char for char in run if char not in _STOP)
    result.extend(word for word in _ASCII_WORD.findall(lowered) if len(word) > 1)
    return result


def vectorize(text: str) -> Counter[str]:
    return Counter(tokens(text))


def cosine(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    dot = sum(value * right.get(key, 0) for key, value in left.items())
    if not dot:
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def coverage(query_vector: Counter[str], document_vector: Counter[str]) -> float:
    """Share of the query's distinct tokens present in the document.

    Presence, not term frequency: a long document repeating one common bigram
    should not outrank a short message that actually matches the query. Plain
    cosine also lets a one-token message that shares one character look perfect.
    """
    if not query_vector:
        return 0.0
    has_bigram = any(
        len(token) == 2 and all("一" <= char <= "鿿" for char in token)
        for token in query_vector
    )
    matched = 0.0
    total = 0.0
    for token in query_vector:
        is_cjk = all("一" <= char <= "鿿" for char in token)
        # Once the query has Chinese bigrams, single characters are dropped:
        # they would otherwise match almost any long Chinese document.
        if is_cjk and len(token) == 1 and has_bigram:
            continue
        weight = 3.0 if is_cjk and len(token) == 2 else 1.0
        total += weight
        if document_vector.get(token):
            matched += weight
    return matched / total if total else 0.0


def cjk_bigrams(query_vector: Counter[str]) -> list[str]:
    return [
        token
        for token in query_vector
        if len(token) == 2 and all("一" <= char <= "鿿" for char in token)
    ]


def cosine_float(left: Iterable[float], right: Iterable[float]) -> float:
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right):
        dot += a * b
        left_norm += a * a
        right_norm += b * b
    if not left_norm or not right_norm:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)


def index_status(conn: sqlite3.Connection) -> dict[str, Any]:
    try:
        row = conn.execute("SELECT COUNT(*) AS n, MAX(model) AS model FROM embeddings").fetchone()
    except sqlite3.OperationalError:
        return {"count": 0, "model": None}
    return {"count": int(row["n"] or 0), "model": row["model"] if row else None}


def _embed(texts: list[str], config: dict[str, str]) -> list[list[float]]:
    # Connect directly: never forward private text through a proxy or redirect.
    try:
        url = urlsplit(config["url"])
        port = url.port
    except ValueError as exc:
        raise RuntimeError("无效的本机 embedding 地址") from exc
    if (
        url.scheme not in {"http", "https"}
        or url.hostname not in {"127.0.0.1", "::1", "localhost"}
        or url.username is not None
    ):
        raise RuntimeError("embedding 仅允许本机 127.0.0.1、[::1] 或 localhost")
    client = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    conn = client(url.hostname, port if port is not None else client.default_port, timeout=120)
    payload = json.dumps({"model": config["model"], "input": texts}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if config["key"]:
        headers["Authorization"] = f"Bearer {config['key']}"
    try:
        path = (url.path or "/") + ("?" + url.query if url.query else "")
        conn.request("POST", path, body=payload, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"embedding request failed: HTTP {response.status}")
        data = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError(f"embedding request failed: {exc}") from exc
    finally:
        conn.close()
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != len(texts):
        raise RuntimeError("embedding 返回的向量数量与请求不符")
    try:
        if any("index" in row for row in rows):
            rows.sort(key=lambda item: item["index"])
            if [row["index"] for row in rows] != list(range(len(texts))):
                raise ValueError("invalid indices")
        vectors = [list(map(float, row["embedding"])) for row in rows]
        if not vectors or not vectors[0] or any(len(v) != len(vectors[0]) for v in vectors):
            raise ValueError("invalid dimensions")
        return vectors
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("embedding 返回的向量格式有误") from exc


def build_index(
    conn: sqlite3.Connection,
    *,
    limit: int | None = None,
    batch: int = 16,
) -> dict[str, Any]:
    config = embedding_config()
    if config is None:
        raise RuntimeError(
            "未配置 embedding。设置 RAGE_EMBED_URL 和 RAGE_EMBED_MODEL，"
            "例如 Ollama：RAGE_EMBED_URL=http://127.0.0.1:11434/v1/embeddings "
            "RAGE_EMBED_MODEL=nomic-embed-text"
        )
    conn.executescript(SCHEMA_SQL)
    sql = """
        SELECT m.id, m.text FROM messages m
        WHERE m.role = 'user' AND m.text IS NOT NULL AND m.text != ''
        ORDER BY COALESCE(m.ts, '') DESC
    """
    if limit:
        sql += " LIMIT ?"
        rows = conn.execute(sql, (int(limit),)).fetchall()
    else:
        rows = conn.execute(sql).fetchall()
    indexed = 0
    model = config["model"]
    timestamp = datetime.now(timezone.utc).isoformat()
    for start in range(0, len(rows), max(1, batch)):
        chunk = rows[start : start + max(1, batch)]
        vectors = _embed([row["text"] for row in chunk], config)
        for row, vector in zip(chunk, vectors):
            conn.execute(
                """
                INSERT OR REPLACE INTO embeddings (message_id, model, dim, vector, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    model,
                    len(vector),
                    array("f", vector).tobytes(),
                    timestamp,
                ),
            )
            indexed += 1
        conn.commit()
    return {"indexed": indexed, "model": model, "total": len(rows)}


def _excerpt(text: str, query: str, limit: int = 220) -> str:
    for term in query.split():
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


def _items(
    conn: sqlite3.Connection,
    candidates: list[tuple[Any, float]],
    query: str,
    mode: str,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for row, similarity in candidates:
        try:
            categories = json.loads(row["categories"] or "{}")
        except json.JSONDecodeError:
            categories = {}
        try:
            flags = json.loads(row["flags"] or "[]")
        except json.JSONDecodeError:
            flags = []
        results.append(
            {
                "id": row["id"],
                "ts": row["ts"],
                "source": row["source"],
                "source_label": SOURCE_LABELS.get(row["source"], row["source"]),
                "model": row["model"],
                "project": row["project"],
                "conversation_title": row["conversation_title"],
                "score": row["score"],
                "is_event": bool(row["is_event"]) if row["is_event"] is not None else False,
                "categories": categories,
                "flags": flags,
                "similarity": round(float(similarity), 4),
                "mode": mode,
                "excerpt": _excerpt(row["text"] or "", query),
            }
        )
    return results


def _rows(
    conn: sqlite3.Connection,
    *,
    days: int | None,
    source: str | None,
    events_only: bool,
    model: str | None,
    now: datetime | None,
) -> list[sqlite3.Row]:
    sql = """
        SELECT m.id, m.ts, m.source, m.model, m.project, m.text,
               c.title AS conversation_title,
               s.score, s.is_event, s.categories, s.flags, e.vector
        FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        LEFT JOIN scores s ON s.message_id = m.id
        LEFT JOIN embeddings e ON e.message_id = m.id AND e.model = ?
        WHERE m.role = 'user' AND m.text IS NOT NULL AND m.text != ''
    """
    params: list[Any] = [model]
    if events_only:
        sql += " AND s.is_event = 1"
    if source:
        sql += " AND m.source = ?"
        params.append(source)
    if days is not None:
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
        sql += " AND m.ts >= ?"
        params.append(cutoff.isoformat())
    return conn.execute(sql, params).fetchall()


def search(
    conn: sqlite3.Connection,
    query: str,
    *,
    source: str | None = None,
    days: int | None = None,
    events_only: bool = False,
    limit: int = 20,
    now: datetime | None = None,
) -> dict[str, Any]:
    query = (query or "").strip()
    if not query:
        return {"query": query, "mode": "empty", "results": []}
    config = embedding_config()
    rows = _rows(
        conn,
        days=days,
        source=source,
        events_only=events_only,
        model=config["model"] if config else None,
        now=now,
    )
    # Do not silently drop new turns or compare scores from different models.
    if config and rows and all(row["vector"] for row in rows):
        try:
            query_vector = _embed([query], config)[0]
            candidates: list[tuple[Any, float]] = []
            for row in rows:
                vector = array("f")
                vector.frombytes(row["vector"])
                if len(vector) != len(query_vector):
                    raise ValueError("embedding dimension mismatch")
                similarity = cosine_float(query_vector, vector)
                if similarity > 0.05:
                    candidates.append((row, similarity))
            candidates.sort(key=lambda item: item[1], reverse=True)
            return {
                "query": query,
                "mode": "embedding",
                "model": config["model"],
                "results": _items(conn, candidates[:limit], query, "embedding"),
            }
        except (RuntimeError, ValueError):
            pass  # fall back to local token coverage
    query_vector = vectorize(query)
    bigrams = cjk_bigrams(query_vector)
    candidates = []
    for row in rows:
        document_vector = vectorize(strip_tags(row["text"] or ""))
        if bigrams and not any(token in document_vector for token in bigrams):
            continue
        similarity = coverage(query_vector, document_vector)
        if similarity >= 0.1:
            candidates.append((row, similarity))
    candidates.sort(key=lambda item: (item[1], item[0]["score"] or 0), reverse=True)
    return {
        "query": query,
        "mode": "local-bigram",
        "results": _items(conn, candidates[:limit], query, "local-bigram"),
    }
