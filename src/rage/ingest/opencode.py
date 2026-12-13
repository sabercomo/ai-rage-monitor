from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import from_epoch, is_noise_text, strip_tags

SOURCE = "opencode"


def default_db() -> Path | None:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "opencode"
    value = os.environ.get("OPENCODE_DB") or "opencode.db"
    return None if value == ":memory:" else data / Path(value).expanduser()


def _object(value: str | None) -> dict:
    data = json.loads(value) if value else {}
    if not isinstance(data, dict):
        raise ValueError("OpenCode 记录不是 JSON 对象")
    return data


def _visible(parts: list) -> str:
    return "\n".join(p["text"] for p in parts
                     if isinstance(p, dict) and p.get("type") == "text"
                     and not (p.get("synthetic") or p.get("ignored"))
                     and isinstance(p.get("text"), str))


def _session(db: sqlite3.Connection, session: sqlite3.Row, modern: bool, split: bool) -> Conversation | None:
    ident = session["id"]
    conv = Conversation(SOURCE, ident, title=session["title"] or "", project=session["directory"])
    # The revert target and subsequent draft history are hidden in the native UI.
    stop = _object(session["revert"]).get("messageID")
    if modern:
        rows = db.execute(
            "SELECT id, type, data, time_created FROM session_message WHERE session_id=? ORDER BY seq",
            (ident,),
        )
    else:
        rows = db.execute(
            "SELECT id, NULL AS type, data, time_created FROM message WHERE session_id=? ORDER BY time_created,id",
            (ident,),
        )
    for row in rows:
        mid = row["id"]
        if mid == stop:
            break
        if modern and row["type"] not in ("user", "assistant"):
            continue
        if modern and session["fork_session_id"] and row["time_created"] <= session["time_created"]:
            continue  # OpenCode copies the fork prefix with the original timestamps.
        data = _object(row["data"])
        role = row["type"] if modern else data.get("role")
        if role not in ("user", "assistant") or data.get("synthetic") or data.get("ignored"):
            continue
        if role == "assistant" and (data.get("summary") or data.get("error")):
            continue
        if modern:
            if role == "user":
                text = data.get("text") if isinstance(data.get("text"), str) else ""
            else:
                parts = []
                if split:
                    parts.extend({"type": "text", **_object(p["data"])} for p in db.execute(
                        "SELECT data FROM session_part WHERE message_id=? AND type='text' ORDER BY ordinal",
                        (mid,),
                    ))
                inline = data.get("content")
                if isinstance(inline, list):
                    parts.extend(inline)
                text = _visible(parts)
            model = data.get("model")
            model = model.get("id") if isinstance(model, dict) else None
        else:
            text = _visible([_object(p["data"]) for p in db.execute(
                "SELECT data FROM part WHERE message_id=? ORDER BY id", (mid,),
            )])
            model = data.get("modelID")
        text = strip_tags(text)
        if is_noise_text(text):
            continue
        conv.messages.append(
            Message(SOURCE, ident, mid, role, text, from_epoch(row["time_created"] / 1000),
                    model if role == "assistant" and isinstance(model, str) else None, conv.project)
        )
    return conv if any(m.role == "user" for m in conv.messages) else None


def iter_conversations(path: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    uri = Path(path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        tables = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        modern = {"session_v2", "session_message"} <= tables
        legacy = {"session", "message", "part"} <= tables
        if not (modern or legacy):
            raise ValueError("未识别的 OpenCode SQLite 会话结构")
        scanned = 0
        errors = []
        for table in (["session_v2"] if modern else []) + (["session"] if legacy else []):
            exclude = " AND id NOT IN (SELECT id FROM session_v2)" if modern and table == "session" else ""
            for row in db.execute(f"SELECT * FROM {table} WHERE parent_id IS NULL{exclude} ORDER BY id"):
                if max_files is not None and scanned >= max_files:
                    break
                scanned += 1
                try:
                    conv = _session(db, row, table == "session_v2", "session_part" in tables)
                except (ValueError, TypeError) as exc:
                    errors.append(f"{row['id']}: {exc}")
                    continue
                if conv is not None:
                    yield conv
        if errors:
            raise ValueError(f"{len(errors)} 个 OpenCode 会话未完整读取（{errors[0]}）")
