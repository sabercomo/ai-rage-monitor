from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import store
from .ingest import antigravity, chatgpt, claude_ai, claude_code, codex
from .lexicon import Lexicon, ScoreResult
from .models import Conversation, Message
from .text import parse_iso, strip_tags

SOURCE_ORDER = ("claude_code", "codex", "antigravity", "claude_ai", "chatgpt")
SOURCE_LABELS = {
    "claude_code": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "claude_ai": "Claude.ai",
    "chatgpt": "ChatGPT",
    "magpie": "Magpie",
}


def default_antigravity_roots() -> list[Path]:
    home = Path.home()
    roots = [
        home / ".gemini" / "antigravity",
        home / ".gemini" / "antigravity-cli",
        home / "Library" / "Application Support" / "orca" / "agy-sessions",
    ]
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        roots.extend(
            [
                home / ".gemini" / "antigravity",
                home / ".gemini" / "antigravity-cli",
                local / "orca" / "agy-sessions",
            ]
        )
    seen: list[Path] = []
    for root in roots:
        if root.exists() and root not in seen:
            seen.append(root)
    return seen


@dataclass
class SourceResult:
    conversations: int = 0
    human_messages: int = 0
    assistant_messages: int = 0
    events: int = 0
    errors: int = 0


def _finalize(conv: Conversation, lex: Lexicon) -> dict[str, ScoreResult]:
    if not conv.messages:
        return {}

    assistant_models = [m.model for m in conv.messages if m.role == "assistant" and m.model]
    default_model = conv.model or (assistant_models[-1] if assistant_models else None)
    first_assistant_model = assistant_models[0] if assistant_models else None

    for msg in conv.messages:
        if msg.role == "assistant" and not msg.model:
            msg.model = default_model
    if not conv.model:
        conv.model = default_model

    last_assistant_text: str | None = None
    last_assistant_model: str | None = None
    prev_user_text: str | None = None
    scores: dict[str, ScoreResult] = {}

    for msg in conv.messages:
        if msg.role == "assistant":
            if msg.text:
                last_assistant_text = msg.text
                if msg.model:
                    last_assistant_model = msg.model
            continue

        msg.prev_assistant_text = last_assistant_text
        msg.prev_assistant_model = last_assistant_model
        if not msg.model:
            msg.model = last_assistant_model or default_model or first_assistant_model
        result = lex.score(
            msg.text,
            prev_user_text=prev_user_text,
            prev_assistant_text=last_assistant_text,
        )
        scores[msg.key] = result
        prev_user_text = msg.text

    timestamps = [m.ts for m in conv.messages if m.ts is not None]
    if timestamps:
        conv.started_at = min(timestamps)
        conv.ended_at = max(timestamps)
    if not conv.title:
        first_user = next((m.text for m in conv.messages if m.role == "user"), "")
        conv.title = first_user[:60]
    if not conv.project:
        conv.project = next((m.project for m in conv.messages if m.project), None)
    return scores


def ingest_turn(
    db_path: str | Path,
    payload: dict[str, Any],
    *,
    lexicon_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Store one real-time turn from Magpie hooks and score it.

    A session keeps its recent messages so "AI 认错后下一轮" still works; the
    session is capped at 40 messages to keep rescoring cheap.
    """
    user_text = strip_tags(payload.get("user_text") or "").strip()
    if not user_text:
        return None
    assistant_text = strip_tags(payload.get("assistant_text") or "").strip()
    model = str(payload.get("model") or "").strip() or None
    timestamp = parse_iso(payload.get("ts")) or datetime.now(timezone.utc)
    session = re.sub(r"[^A-Za-z0-9_.:-]", "-", str(payload.get("session") or ""))[:80]
    digest = hashlib.sha1(
        f"{session}|{timestamp.isoformat()}|{user_text}".encode("utf-8")
    ).hexdigest()[:16]
    source_id = session or f"adhoc-{digest}"
    conversation_id = f"magpie:{source_id}"

    lex = Lexicon.load_default() if lexicon_path is None else Lexicon.load(lexicon_path)
    conn = store.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, role, ts, text, model
            FROM messages WHERE conversation_id = ?
            ORDER BY COALESCE(ts, ''), rowid
            """,
            (conversation_id,),
        ).fetchall()
        messages: list[Message] = []
        for row in rows[-40:]:
            messages.append(
                Message(
                    source="magpie",
                    source_id=source_id,
                    message_id=str(row["id"]).rsplit(":", 1)[-1],
                    role=str(row["role"]),
                    text=row["text"] or "",
                    ts=parse_iso(row["ts"]),
                    model=row["model"],
                )
            )
        known = {message.message_id for message in messages}
        user_id = f"u-{digest}"
        if user_id not in known:
            messages.append(
                Message(
                    source="magpie",
                    source_id=source_id,
                    message_id=user_id,
                    role="user",
                    text=user_text,
                    ts=timestamp,
                    model=model,
                )
            )
            if assistant_text:
                messages.append(
                    Message(
                        source="magpie",
                        source_id=source_id,
                        message_id=f"a-{digest}",
                        role="assistant",
                        text=assistant_text,
                        ts=timestamp,
                        model=model,
                    )
                )
        if not any(message.role == "user" for message in messages):
            return None
        conversation = Conversation(
            source="magpie",
            source_id=source_id,
            title=user_text[:60],
            model=model,
            messages=messages,
        )
        scores = _finalize(conversation, lex)
        store.save_conversation(conn, conversation, scores, lex.version)
        score = scores.get(f"magpie:{source_id}:{user_id}")
        return {
            "conversation_id": conversation.key,
            "message_id": f"magpie:{source_id}:{user_id}",
            "score": score.score if score else 0.0,
            "is_event": bool(score and score.is_event),
            "categories": score.categories if score else {},
            "flags": score.flags if score else [],
        }
    finally:
        conn.close()


def _iter_source(
    source: str,
    path: Path | list[Path],
    max_files: int | None,
) -> Iterable[Conversation]:
    if source == "claude_code":
        return claude_code.iter_conversations(path, max_files=max_files)
    if source == "codex":
        return codex.iter_conversations(path, max_files=max_files)
    if source == "claude_ai":
        return claude_ai.iter_conversations(path, max_files=max_files)
    if source == "chatgpt":
        return chatgpt.iter_conversations(path, max_files=max_files)
    if source == "antigravity":
        roots = path if isinstance(path, (list, tuple)) else [path]
        return (
            conversation
            for root in roots
            for conversation in antigravity.iter_conversations(root, max_files=max_files)
        )
    return ()


def rescore(
    db_path: str | Path,
    *,
    lexicon_path: str | Path | None = None,
) -> dict[str, Any]:
    """Rescore existing stored messages without reading source logs or clearing the DB."""
    lex = Lexicon.load_default() if lexicon_path is None else Lexicon.load(lexicon_path)
    conn = store.connect(db_path)
    run_id = store.start_scan_run(conn)
    conversations = 0
    human_messages = 0
    events = 0
    try:
        rows = conn.execute(
            """
            SELECT id, source, source_id, title, project, model, started_at, ended_at
            FROM conversations ORDER BY id
            """
        ).fetchall()
        for row in rows:
            prefix = f"{row['id']}:"
            message_rows = conn.execute(
                """
                SELECT id, role, ts, text, model, project, meta
                FROM messages WHERE conversation_id = ?
                ORDER BY COALESCE(ts, ''), rowid
                """,
                (row["id"],),
            ).fetchall()
            messages: list[Message] = []
            for item in message_rows:
                message_id = str(item["id"])
                if message_id.startswith(prefix):
                    message_id = message_id[len(prefix):]
                try:
                    meta = json.loads(item["meta"] or "{}")
                except json.JSONDecodeError:
                    meta = {}
                messages.append(
                    Message(
                        source=row["source"],
                        source_id=row["source_id"],
                        message_id=message_id,
                        role=item["role"],
                        text=item["text"] or "",
                        ts=parse_iso(item["ts"]),
                        model=item["model"],
                        project=item["project"],
                        meta=meta,
                    )
                )
            conversation = Conversation(
                source=row["source"],
                source_id=row["source_id"],
                title=row["title"] or "",
                project=row["project"],
                model=row["model"],
                started_at=parse_iso(row["started_at"]),
                ended_at=parse_iso(row["ended_at"]),
                messages=messages,
            )
            scores = _finalize(conversation, lex)
            if not scores:
                continue
            store.save_conversation(conn, conversation, scores, lex.version)
            conversations += 1
            human_messages += sum(1 for message in conversation.messages if message.role == "user")
            events += sum(1 for result in scores.values() if result.is_event)
        counts = store.db_counts(conn)
        store.finish_scan_run(
            conn,
            run_id,
            {
                "mode": "rescore",
                "total": {
                    "conversations": conversations,
                    "human_messages": human_messages,
                    "events": events,
                },
            },
        )
        return {
            "db": str(Path(db_path).expanduser()),
            "mode": "rescore",
            "conversations": counts.get("conversations", conversations),
            "human_messages": counts.get("human_messages", human_messages),
            "events": counts.get("events", events),
            "lexicon_version": lex.version,
            "score_version": store.SCORE_VERSION,
        }
    finally:
        conn.close()


def scan(
    db_path: str | Path,
    *,
    sources: Iterable[str] = SOURCE_ORDER,
    paths: dict[str, str | Path | list[Path]] | None = None,
    max_files: int | None = None,
    reset: bool = False,
    lexicon_path: str | Path | None = None,
) -> dict:
    paths = paths or {}
    lex = Lexicon.load_default() if lexicon_path is None else Lexicon.load(lexicon_path)
    conn = store.connect(db_path)
    if reset:
        store.reset_database(conn)
    run_id = store.start_scan_run(conn)

    counts: dict[str, SourceResult] = {source: SourceResult() for source in sources}
    for source in sources:
        path_value = paths.get(source)
        if not path_value:
            print(f"[skip] {SOURCE_LABELS.get(source, source)}: no path", file=sys.stderr)
            continue
        if isinstance(path_value, (list, tuple)):
            existing = [Path(item).expanduser() for item in path_value]
            existing = [item for item in existing if item.exists()]
            if not existing:
                print(
                    f"[skip] {SOURCE_LABELS.get(source, source)}: no paths found",
                    file=sys.stderr,
                )
                continue
            path = existing if len(existing) > 1 else existing[0]
            display = ", ".join(str(item) for item in existing)
        else:
            path = Path(path_value).expanduser()
            if not path.exists():
                print(
                    f"[skip] {SOURCE_LABELS.get(source, source)}: {path} not found",
                    file=sys.stderr,
                )
                continue
            display = str(path)

        counter = counts[source]
        print(f"[scan] {SOURCE_LABELS.get(source, source)}: {display}", file=sys.stderr)
        try:
            conversations = _iter_source(source, path, max_files)
            for conv in conversations:
                try:
                    scores = _finalize(conv, lex)
                    if not scores:
                        continue
                    store.save_conversation(conn, conv, scores, lex.version)
                    counter.conversations += 1
                    counter.human_messages += sum(1 for m in conv.messages if m.role == "user")
                    counter.assistant_messages += sum(
                        1 for m in conv.messages if m.role == "assistant"
                    )
                    counter.events += sum(1 for result in scores.values() if result.is_event)
                    if counter.conversations % 25 == 0:
                        print(
                            f"[scan] {SOURCE_LABELS.get(source, source)}: "
                            f"{counter.conversations} conversations, "
                            f"{counter.human_messages} human messages",
                            file=sys.stderr,
                        )
                except Exception as exc:  # one bad session should not stop the scan
                    counter.errors += 1
                    print(f"[warn] {source}: {exc}", file=sys.stderr)
        except Exception as exc:
            counter.errors += 1
            print(f"[error] {SOURCE_LABELS.get(source, source)}: {exc}", file=sys.stderr)

    db_counts = store.counts_by_source(conn)
    for source, counter in counts.items():
        row = db_counts.get(source, {})
        counter.conversations = int(row.get("conversations", 0))
        counter.human_messages = int(row.get("human_messages", 0))
        counter.assistant_messages = int(row.get("assistant_messages", 0))
        counter.events = int(row.get("events", 0))

    total = {
        "conversations": sum(c.conversations for c in counts.values()),
        "human_messages": sum(c.human_messages for c in counts.values()),
        "assistant_messages": sum(c.assistant_messages for c in counts.values()),
        "events": sum(c.events for c in counts.values()),
        "errors": sum(c.errors for c in counts.values()),
    }
    store.finish_scan_run(
        conn,
        run_id,
        {
            "sources": {key: asdict(value) for key, value in counts.items()},
            "total": total,
        },
    )
    conn.close()
    return {
        "db": str(Path(db_path).expanduser()),
        "sources": {key: asdict(value) for key, value in counts.items()},
        "total": total,
    }
