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

from . import feedback, store
from .aggregate import SOURCE_LABELS
from .ingest import (
    antigravity, chatgpt, claude_ai, claude_code, codex, deepseek_harness,
    gemini_cli, opencode, pi, qoder,
)
from .lexicon import Lexicon, ScoreResult
from .models import Conversation, Message
from .text import parse_iso, strip_tags

_LOCAL_READERS = {
    "claude_code": claude_code.iter_conversations,
    "codex": codex.iter_conversations,
    "antigravity": antigravity.iter_conversations,
    "qoder": qoder.iter_conversations,
    "deepseek_harness": deepseek_harness.iter_conversations,
    "pi": pi.iter_conversations,
    "gemini_cli": gemini_cli.iter_conversations,
    "opencode": opencode.iter_conversations,
}
DEFAULT_LOCAL_SOURCES = tuple(_LOCAL_READERS)
_FILE_READERS = {
    **_LOCAL_READERS,
    "claude_ai": claude_ai.iter_conversations,
    "chatgpt": chatgpt.iter_conversations,
}
SOURCE_ORDER = tuple(_FILE_READERS)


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


def default_local_paths() -> dict[str, Path | list[Path] | None]:
    home = Path.home()
    qoder_db = None
    if sys.platform == "darwin":
        qoder_db = home / "Library/Application Support/com.qoder.app.stable/main.sqlite"
    elif sys.platform == "win32":
        roaming = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        qoder_db = [
            roaming / app / "main.sqlite"
            for app in ("com.qoder.app.stable", "com.qodercn.app.stable")
            if (roaming / app / "main.sqlite").is_file()
        ]
    return {
        "claude_code": home / ".claude" / "projects",
        "codex": home / ".codex",
        "antigravity": default_antigravity_roots(),
        "qoder": qoder_db,
        "deepseek_harness": home / ".dsh" / "sessions",
        "pi": pi.default_root(),
        "gemini_cli": gemini_cli.default_root(),
        "opencode": opencode.default_db(),
    }


@dataclass
class SourceResult:
    conversations: int = 0
    human_messages: int = 0
    assistant_messages: int = 0
    events: int = 0
    errors: int = 0


def _finalize(
    conv: Conversation,
    lex: Lexicon,
    *,
    prev_user_text: str | None = None,
    last_assistant_text: str | None = None,
    last_assistant_model: str | None = None,
) -> dict[str, ScoreResult]:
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

    Only the preceding user and assistant messages are needed for scoring.
    Earlier turns are never rewritten or truncated.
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
    user = Message("magpie", source_id, f"u-{digest}", "user", user_text, timestamp, model)
    conversation = Conversation(
        source="magpie",
        source_id=source_id,
        title=user_text[:60],
        model=model,
        messages=[user],
    )
    if assistant_text:
        conversation.messages.append(
            Message("magpie", source_id, f"a-{digest}", "assistant", assistant_text, timestamp, model)
        )

    lex = Lexicon.load_default() if lexicon_path is None else Lexicon.load(lexicon_path)
    conn = store.connect(db_path)
    lex.reviewer = feedback.cached_reviewer(conn)
    try:
        # Serialize duplicate detection, context lookup and append across HTTP workers.
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT score, is_event, categories, flags FROM scores WHERE message_id = ?",
            (user.key,),
        ).fetchone()
        if existing:
            return {
                "conversation_id": conversation.key,
                "message_id": user.key,
                "score": existing["score"],
                "is_event": bool(existing["is_event"]),
                "categories": json.loads(existing["categories"]),
                "flags": json.loads(existing["flags"]),
            }

        def previous(role: str):
            return conn.execute(
                """
                SELECT text, model FROM messages
                WHERE conversation_id = ? AND role = ? AND ts <= ?
                ORDER BY ts DESC, rowid DESC LIMIT 1
                """,
                (conversation.key, role, timestamp.isoformat()),
            ).fetchone()

        prev_user = previous("user")
        prev_assistant = previous("assistant")
        scores = _finalize(
            conversation,
            lex,
            prev_user_text=prev_user["text"] if prev_user else None,
            last_assistant_text=prev_assistant["text"] if prev_assistant else None,
            last_assistant_model=prev_assistant["model"] if prev_assistant else None,
        )
        store.save_conversation(conn, conversation, scores, lex.version, append=True)
        score = scores[user.key]
        return {
            "conversation_id": conversation.key,
            "message_id": user.key,
            "score": score.score,
            "is_event": score.is_event,
            "categories": score.categories,
            "flags": score.flags,
        }
    finally:
        conn.close()


def _iter_source(
    source: str,
    path: Path | list[Path],
    max_files: int | None,
) -> Iterable[Conversation]:
    reader = _FILE_READERS.get(source)
    if reader is None:
        return ()
    roots = path if isinstance(path, list) else [path]
    return (
        conversation for root in roots
        for conversation in reader(root, max_files=max_files)
    )


def rescore(
    db_path: str | Path,
    *,
    lexicon_path: str | Path | None = None,
    reviewer: feedback.Reviewer | None = None,
) -> dict[str, Any]:
    """Rescore existing stored messages without reading source logs or clearing the DB."""
    lex = Lexicon.load_default() if lexicon_path is None else Lexicon.load(lexicon_path)
    conn = store.connect(db_path)
    lex.reviewer = reviewer or feedback.cached_reviewer(conn)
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
            with conn:
                store.save_scores(conn, scores, lex.version)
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
    paths: dict[str, str | Path | list[Path] | None] | None = None,
    max_files: int | None = None,
    reset: bool = False,
    lexicon_path: str | Path | None = None,
) -> dict:
    paths = default_local_paths() if paths is None else paths
    lex = Lexicon.load_default() if lexicon_path is None else Lexicon.load(lexicon_path)
    conn = store.connect(db_path)
    lex.reviewer = feedback.cached_reviewer(conn)
    run_id = store.start_scan_run(conn)

    counts: dict[str, SourceResult] = {source: SourceResult() for source in sources}
    for source, counter in counts.items():
        path_value = paths.get(source)
        if not path_value:
            print(f"[skip] {SOURCE_LABELS.get(source, source)}: no path", file=sys.stderr)
            continue
        full_reset = reset and source in SOURCE_ORDER and max_files is None
        if isinstance(path_value, (list, tuple)):
            existing = [Path(item).expanduser() for item in path_value]
            existing = [item for item in existing if item.exists()]
            full_reset = full_reset and len(existing) == len(path_value)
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

        # Prune only after scanning a selected file source successfully.
        # Magpie turns have no backing log from which to recreate them.
        stale = set()
        if full_reset:
            stale = {
                row["id"]
                for row in conn.execute("SELECT id FROM conversations WHERE source = ?", (source,))
            }
        print(f"[scan] {SOURCE_LABELS.get(source, source)}: {display}", file=sys.stderr)
        try:
            conversations = _iter_source(source, path, max_files)
            for conv in conversations:
                try:
                    scores = _finalize(conv, lex)
                    if not scores:
                        continue
                    store.save_conversation(conn, conv, scores, lex.version)
                    stale.discard(conv.key)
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
                    conn.rollback()
                    counter.errors += 1
                    print(f"[warn] {source}: {exc}", file=sys.stderr)
            if stale and not counter.errors:
                with conn:
                    conn.executemany(
                        "DELETE FROM conversations WHERE id = ?", ((key,) for key in stale)
                    )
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
