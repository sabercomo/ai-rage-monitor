"""Read Google Antigravity conversations.

Antigravity (the IDE and the local `agy` CLI) keeps one SQLite file per
conversation under ``conversations/``. User turns are ``steps.step_type = 14``;
the payload is a protobuf with the text and step metadata. Assistant prose is
not stored in this DB reliably, so this source contributes user messages (and
therefore the rage score); the assistant side is left empty.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message

SOURCE = "antigravity"

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_HEX_RE = re.compile(r"^[0-9a-f]{16,64}$", re.I)
_MODEL_RE = re.compile(r"\b(?:gemini|claude|gpt|deepseek|kimi|glm|qwen)[A-Za-z0-9._-]+\b", re.I)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SKIP_PREFIXES = (
    "b$",
    "$",
    "call_",
    "sessionID",
    "file://",
    "http://",
    "https://",
    "req_",
    "toolu_",
    "[Attachment",
    "[Notice]",
    "Task id",
    "As IDE feedback",
    "<user_information>",
    "<CONTEXT_SUMMARY>",
    "<PLAN>",
    "## Inline visuals",
    "Orca can show",
    "The user is requesting",
    "You are an",
    "You are the",
    "/Users/",
    "/home/",
    "/var/",
    "/tmp/",
    "C:\\\\",
    "client_msg:",
)
_SKIP_NAMES = {
    "sessionID",
    "update_focus",
    "read_file",
    "run_command",
    "ANTIGRAVITY_AGENT",
    "GIT_PAGER",
    "GIT_EDITOR",
}


def _varint(data: bytes, index: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while index < len(data):
        byte = data[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, index
        shift += 7
        if shift > 63:
            break
    raise ValueError("bad varint")


def _fields(data: bytes):
    index = 0
    while index < len(data):
        key, index = _varint(data, index)
        field = key >> 3
        wire = key & 7
        if wire == 0:
            value, index = _varint(data, index)
            yield field, wire, value
        elif wire == 1:
            index += 8
        elif wire == 5:
            index += 4
        elif wire == 2:
            length, index = _varint(data, index)
            if length < 0 or index + length > len(data):
                return
            yield field, wire, data[index : index + length]
            index += length
        else:
            return


def _strings(data: bytes, out: list[str], depth: int = 0) -> None:
    try:
        fields = list(_fields(data))
    except ValueError:
        return
    for _field, wire, value in fields:
        if wire != 2:
            continue
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
        if text and len(text) >= 2:
            printable = sum(char.isprintable() or char in "\n\t" for char in text) / len(text)
            if printable > 0.9:
                out.append(text)
        if depth < 5:
            _strings(value, out, depth + 1)


def _clean(text: str) -> str:
    """Drop protobuf wrappers and attachment noise from one candidate."""
    text = _CONTROL_RE.sub("", text).strip()
    # "@[file]" mentions prefix the user's actual instruction.
    text = re.sub(r"^(?:@\[[^\]]*\]\s*)+", "", text).strip()
    # Leading protobuf length bytes and list markers survive as punctuation.
    text = re.sub(r"^[\s.。·•\-—&$#@%^*\\]+", "", text).strip()
    while text.startswith("*") or text.startswith("-") or text.startswith("•"):
        text = text[1:].lstrip()
    if "[Attachment" in text:
        text = text.split("[Attachment", 1)[0].rstrip()
    if text.startswith(_SKIP_PREFIXES):
        return ""
    if "file://" in text or "/Users/" in text or "client_msg:" in text:
        return ""
    # A bare identifier or a #event-style step is a system step.
    if re.fullmatch(r"[a-z][a-z0-9_]{7,}", text) or re.fullmatch(r"#[a-z][a-z0-9_]+", text):
        return ""
    # Antigravity injects its built-in skill menu as a user-shaped payload.
    if "antigravity_guide" in text and any(
        marker in text
        for marker in ("agy-customizations", "migrate-workflows", "migrate-agent-settings")
    ):
        return ""
    return text


def _user_text(payload: bytes | None) -> str:
    if not payload:
        return ""
    candidates: list[str] = []
    _strings(payload, candidates)
    best = ""
    best_score = -1
    for raw in candidates:
        text = _clean(raw)
        if not text or _UUID_RE.match(text) or _HEX_RE.match(text):
            continue
        if text in _SKIP_NAMES:
            continue
        if len(text) < 2:
            continue
        han = len(re.findall(r"[一-鿿]", text))
        letters = sum(char.isalpha() for char in text)
        if han == 0 and letters < 3:
            continue
        # Prefer the longest human-looking leaf; wrappers with control bytes
        # were already stripped, so this picks the inner text.
        score = (10 if han else 0) + min(len(text), 400) + (2 if " " in text else 0)
        # A protobuf length byte can survive as one leading ASCII character
        # ("0哎服了…", "C让它…"). The cleaner inner leaf is preferred.
        if re.match(r"^[A-Za-z0-9]{1,3}[一-鿿]", text):
            score -= 30
        if re.match(r"^[&$#@%^*\\\-]{1,5}[一-鿿]", text):
            score -= 30
        if score > best_score:
            best_score = score
            best = text
    return best.strip()


def _timestamp(metadata: bytes | None) -> datetime | None:
    if not metadata:
        return None
    try:
        fields = list(_fields(metadata))
    except ValueError:
        return None
    for field, wire, value in fields:
        if field == 1 and wire == 2:
            seconds = nanos = None
            try:
                sub = list(_fields(value))
            except ValueError:
                continue
            for sub_field, sub_wire, sub_value in sub:
                if sub_field == 1 and sub_wire == 0:
                    seconds = sub_value
                elif sub_field == 2 and sub_wire == 0:
                    nanos = sub_value
            if seconds and 1_000_000_000 < seconds < 3_000_000_000:
                return datetime.fromtimestamp(seconds, timezone.utc).replace(
                    microsecond=(nanos or 0) // 1000
                )
    return None


def _model(conn: sqlite3.Connection) -> str | None:
    counts: dict[str, int] = {}
    try:
        rows = conn.execute("SELECT data FROM executor_metadata").fetchall()
    except sqlite3.OperationalError:
        return None
    for row in rows:
        data = row["data"] if isinstance(row, sqlite3.Row) else row[0]
        if not isinstance(data, bytes):
            continue
        texts: list[str] = []
        _strings(data, texts)
        for text in texts:
            for match in _MODEL_RE.findall(text):
                name = match.strip(".,:;()[]")
                if len(name) < 8 or "-" not in name:
                    continue
                if not any(char.isdigit() for char in name) and not name.lower().startswith("claude-"):
                    continue
                counts[name] = counts.get(name, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda item: item[1])[0]


def _conversation_files(root: Path) -> list[Path]:
    if root.is_file() and root.suffix == ".db":
        return [root]
    files: list[Path] = []
    for pattern in (
        "conversations/*.db",
        "conversations_archive/*.db",
        "agy-sessions/*/conversations/*.db",
        "*/conversations/*.db",
        "*.db",
    ):
        files.extend(root.glob(pattern))
    return sorted({path for path in files if path.is_file()})


def iter_conversations(root: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    root = Path(root).expanduser()
    if not root.exists():
        return
    files = _conversation_files(root)
    if max_files:
        files = files[:max_files]
    seen: set[str] = set()
    for path in files:
        if path.stem in {"conversation_summaries", "declarative_performance_observer"}:
            continue
        if path.stem in seen:
            continue
        seen.add(path.stem)
        conversation = _parse_db(path)
        if conversation is not None:
            yield conversation


def _summary_title(path: Path, conversation_id: str) -> str:
    summary = path.parent.parent / "conversation_summaries.db"
    if not summary.exists():
        return ""
    try:
        conn = sqlite3.connect(f"file:{summary}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT title FROM conversation_summaries WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return ""
    return str(row[0]).strip() if row and row[0] else ""


def _parse_db(path: Path) -> Conversation | None:
    conversation_id = path.stem
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    conn.row_factory = sqlite3.Row
    try:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "steps" not in tables:
            return None
        try:
            rows = conn.execute(
                """
                SELECT idx, step_payload, metadata FROM steps
                WHERE step_type = 14
                ORDER BY idx
                """
            ).fetchall()
        except sqlite3.Error:
            return None
        model = _model(conn)
        fallback_ts = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        messages: list[Message] = []
        for row in rows:
            text = _user_text(row["step_payload"]) or _user_text(row["metadata"])
            if not text:
                continue
            timestamp = _timestamp(row["metadata"]) or fallback_ts
            messages.append(
                Message(
                    source=SOURCE,
                    source_id=conversation_id,
                    message_id=f"step-{row['idx']}",
                    role="user",
                    text=text,
                    ts=timestamp,
                    model=model,
                )
            )
        if not messages:
            return None
        title = _summary_title(path, conversation_id) or messages[0].text[:60]
        return Conversation(
            source=SOURCE,
            source_id=conversation_id,
            title=title[:100],
            model=model,
            messages=messages,
        )
    finally:
        conn.close()
