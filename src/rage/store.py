from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from .lexicon import ScoreResult
from .models import Conversation, Message
from .text import shorten, week_start_for

SCORE_VERSION = "0.4"


def default_db_path() -> Path:
    override = (os.environ.get("RAGE_DB") or "").strip()
    if override:
        return Path(override).expanduser()
    return app_data_dir() / "rage.sqlite"


def app_data_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "AIRageMonitor"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "AIRageMonitor"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "AIRageMonitor"
    return base


def default_lexicon_path() -> Path:
    override = (os.environ.get("RAGE_LEXICON") or "").strip()
    if override:
        return Path(override).expanduser()
    return default_db_path().parent / "lexicon_user.json"


DEFAULT_PREFS: dict[str, object] = {
    "default_range": "7d",
    "remember_last": False,
    "last_range": "7d",
    "menubar_badge": "7d",
}
VALID_DEFAULT_RANGES = ("today", "7d", "30d", "90d", "all")
VALID_MENUBAR_BADGES = ("7d", "today", "follow")
# The tray and report use different request threads in the same daemon.
_prefs_lock = threading.RLock()


def default_prefs_path(db_path: str | Path | None = None) -> Path:
    override = (os.environ.get("RAGE_PREFS") or "").strip()
    if override:
        return Path(override).expanduser()
    if db_path is not None:
        return Path(db_path).expanduser().parent / "prefs.json"
    return default_db_path().parent / "prefs.json"


def _sanitize_prefs(raw: object, base: dict[str, object] | None = None) -> dict[str, object]:
    result = dict(base or DEFAULT_PREFS)
    if not isinstance(raw, dict):
        return result
    default_range = raw.get("default_range")
    if isinstance(default_range, str) and default_range in VALID_DEFAULT_RANGES:
        result["default_range"] = default_range
    last_range = raw.get("last_range")
    if isinstance(last_range, str) and last_range in VALID_DEFAULT_RANGES:
        result["last_range"] = last_range
    remember = raw.get("remember_last")
    if isinstance(remember, bool):
        result["remember_last"] = remember
    badge = raw.get("menubar_badge")
    if isinstance(badge, str) and badge in VALID_MENUBAR_BADGES:
        result["menubar_badge"] = badge
    return result


def load_prefs(path: str | Path | None = None) -> dict[str, object]:
    target = Path(path).expanduser() if path is not None else default_prefs_path()
    try:
        with _prefs_lock:
            raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_PREFS)
    return _sanitize_prefs(raw)


def save_prefs(updates: dict[str, object], path: str | Path | None = None) -> dict[str, object]:
    if not isinstance(updates, dict):
        raise ValueError("偏好设置必须是 JSON 对象。")
    allowed = set(DEFAULT_PREFS)
    unknown = set(updates) - allowed
    if unknown:
        raise ValueError(f"未知偏好项：{', '.join(sorted(unknown))}")
    if "default_range" in updates and updates["default_range"] not in VALID_DEFAULT_RANGES:
        raise ValueError("默认统计周期仅支持 today / 7d / 30d / 90d / all。")
    if "last_range" in updates and updates["last_range"] not in VALID_DEFAULT_RANGES:
        raise ValueError("上次周期仅支持 today / 7d / 30d / 90d / all。")
    if "remember_last" in updates and not isinstance(updates["remember_last"], bool):
        raise ValueError("remember_last 必须是布尔值。")
    if "menubar_badge" in updates and updates["menubar_badge"] not in VALID_MENUBAR_BADGES:
        raise ValueError("角标口径仅支持 7d / today / follow。")

    target = Path(path).expanduser() if path is not None else default_prefs_path()
    with _prefs_lock:
        merged = _sanitize_prefs(updates, base=load_prefs(target))
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        if os.name == "posix":
            os.chmod(temp, 0o600)
        os.replace(temp, target)
    return merged


def resolve_badge_range(prefs: dict[str, object] | None = None) -> str:
    data = _sanitize_prefs(prefs or DEFAULT_PREFS)
    badge = str(data.get("menubar_badge") or "7d")
    if badge == "today":
        return "today"
    if badge == "follow":
        return str(data["default_range"])
    return "7d"


def connect(path: str | Path) -> sqlite3.Connection:
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            source_id TEXT NOT NULL,
            title TEXT,
            project TEXT,
            model TEXT,
            started_at TEXT,
            ended_at TEXT,
            message_count INTEGER NOT NULL DEFAULT 0,
            meta TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_conversations_source
            ON conversations(source, source_id);

        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            role TEXT NOT NULL,
            ts TEXT,
            week_start TEXT,
            text TEXT,
            model TEXT,
            project TEXT,
            prev_assistant_text TEXT,
            prev_assistant_model TEXT,
            meta TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages(ts);
        CREATE INDEX IF NOT EXISTS idx_messages_week ON messages(week_start);
        CREATE INDEX IF NOT EXISTS idx_messages_model ON messages(model);
        CREATE INDEX IF NOT EXISTS idx_messages_role ON messages(role);
        CREATE INDEX IF NOT EXISTS idx_messages_context ON messages(conversation_id, role, ts);

        CREATE TABLE IF NOT EXISTS scores (
            message_id TEXT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            score REAL NOT NULL,
            raw REAL NOT NULL,
            is_event INTEGER NOT NULL,
            categories TEXT NOT NULL,
            matches TEXT NOT NULL,
            lexicon_version TEXT NOT NULL,
            score_version TEXT NOT NULL,
            prev_assistant_apology INTEGER NOT NULL DEFAULT 0,
            prev_assistant_defensive INTEGER NOT NULL DEFAULT 0,
            flags TEXT NOT NULL DEFAULT '[]'
        );
        CREATE INDEX IF NOT EXISTS idx_scores_event ON scores(is_event);

        CREATE TABLE IF NOT EXISTS scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            counts TEXT
        );

        CREATE TABLE IF NOT EXISTS embeddings (
            message_id TEXT PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            dim INTEGER NOT NULL,
            vector BLOB NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    # Older databases predate the flags column; add it without a rebuild.
    score_columns = {row[1] for row in conn.execute("PRAGMA table_info(scores)")}
    if "flags" not in score_columns:
        conn.execute("ALTER TABLE scores ADD COLUMN flags TEXT NOT NULL DEFAULT '[]'")
    conn.commit()


def save_conversation(
    conn: sqlite3.Connection,
    conv: Conversation,
    user_scores: dict[str, ScoreResult],
    lexicon_version: str,
    *,
    append: bool = False,
) -> None:
    conversation_id = conv.key
    started = conv.started_at.isoformat() if conv.started_at else None
    ended = conv.ended_at.isoformat() if conv.ended_at else None
    count = len(conv.messages)
    if append:
        # A live turn is a delta, not a replacement snapshot of the session.
        previous = conn.execute(
            "SELECT started_at, ended_at, message_count FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if previous:
            count += previous["message_count"]
            if previous["started_at"] and (not started or previous["started_at"] < started):
                started = previous["started_at"]
            if previous["ended_at"] and (not ended or previous["ended_at"] > ended):
                ended = previous["ended_at"]
    else:
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
    conn.execute(
        """
        INSERT INTO conversations
            (id, source, source_id, title, project, model, started_at, ended_at, message_count)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            title=excluded.title,
            project=excluded.project,
            model=excluded.model,
            started_at=excluded.started_at,
            ended_at=excluded.ended_at,
            message_count=excluded.message_count
        """,
        (
            conversation_id,
            conv.source,
            conv.source_id,
            conv.title,
            conv.project,
            conv.model,
            started,
            ended,
            count,
        ),
    )

    message_rows = []
    for msg in conv.messages:
        message_rows.append(
            (
                msg.key,
                conversation_id,
                msg.source,
                msg.role,
                msg.ts.isoformat() if msg.ts else None,
                week_start_for(msg.ts),
                msg.text,
                msg.model,
                msg.project,
                shorten(msg.prev_assistant_text, 4000),
                msg.prev_assistant_model,
                json.dumps(msg.meta, ensure_ascii=False) if msg.meta else None,
            )
        )
    conn.executemany(
        """
        INSERT OR REPLACE INTO messages
            (id, conversation_id, source, role, ts, week_start, text, model, project,
             prev_assistant_text, prev_assistant_model, meta)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        message_rows,
    )
    save_scores(conn, user_scores, lexicon_version)
    conn.commit()


def save_scores(
    conn: sqlite3.Connection,
    user_scores: dict[str, ScoreResult],
    lexicon_version: str,
) -> None:
    """Write scores in the caller's transaction, without replacing indexed messages."""
    conn.executemany(
        """
        INSERT OR REPLACE INTO scores
            (message_id, score, raw, is_event, categories, matches, lexicon_version,
             score_version, prev_assistant_apology, prev_assistant_defensive, flags)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            (
                key,
                result.score,
                result.raw,
                int(result.is_event),
                json.dumps(result.categories, ensure_ascii=False),
                json.dumps(result.matches, ensure_ascii=False),
                lexicon_version,
                SCORE_VERSION,
                int(result.apology),
                int(result.defensive),
                json.dumps(result.flags, ensure_ascii=False),
            )
            for key, result in user_scores.items()
        ),
    )


def start_scan_run(conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO scan_runs (started_at) VALUES (?)",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_scan_run(conn: sqlite3.Connection, run_id: int, counts: dict) -> None:
    conn.execute(
        "UPDATE scan_runs SET finished_at = ?, counts = ? WHERE id = ?",
        (datetime.now(timezone.utc).isoformat(), json.dumps(counts, ensure_ascii=False), run_id),
    )
    conn.commit()


def counts_by_source(conn: sqlite3.Connection) -> dict[str, dict[str, int]]:
    rows = conn.execute(
        """
        SELECT m.source,
               COUNT(DISTINCT m.conversation_id) AS conversations,
               SUM(CASE WHEN m.role = 'user' THEN 1 ELSE 0 END) AS human_messages,
               SUM(CASE WHEN m.role = 'assistant' THEN 1 ELSE 0 END) AS assistant_messages
        FROM messages m
        GROUP BY m.source
        """
    ).fetchall()
    result: dict[str, dict[str, int]] = {}
    for row in rows:
        result[row["source"]] = {
            "conversations": int(row["conversations"] or 0),
            "human_messages": int(row["human_messages"] or 0),
            "assistant_messages": int(row["assistant_messages"] or 0),
            "events": 0,
        }
    event_rows = conn.execute(
        """
        SELECT m.source, COUNT(*) AS events
        FROM messages m JOIN scores s ON s.message_id = m.id
        WHERE s.is_event = 1
        GROUP BY m.source
        """
    ).fetchall()
    for row in event_rows:
        result.setdefault(row["source"], {})["events"] = int(row["events"] or 0)
    return result


def db_counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM conversations) AS conversations,
            (SELECT COUNT(*) FROM messages WHERE role = 'user') AS human_messages,
            (SELECT COUNT(*) FROM messages WHERE role = 'assistant') AS assistant_messages,
            (SELECT COUNT(*) FROM scores WHERE is_event = 1) AS events
        """
    ).fetchone()
    return dict(rows) if rows else {}
