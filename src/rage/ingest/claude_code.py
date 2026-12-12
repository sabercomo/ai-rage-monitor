from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import is_noise_text, parse_iso, strip_tags, text_from_content

SOURCE = "claude_code"

_SKIP_PREFIXES = (
    "This session is being continued from a previous conversation",
    "The conversation is summarized",
    "Caveat: The messages below were generated",
    # Another Claude session wrote this turn, not the human.
    "Background (from the session that started this one):",
    "Task (from the session that started this one):",
    "You are a session started from another session",
)
# Claude Code sometimes writes an auto-mode notice into a user turn and
# appends the user's reply after it. Keep the reply, drop the notice.
_AUTO_MODE_NOTICE_RE = re.compile(
    r"^Claude stopped while a notice about auto mode[’']s safety check.*?Continue\.\s*",
    re.IGNORECASE | re.DOTALL,
)


def iter_conversations(root: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    root = Path(root).expanduser()
    if not root.exists():
        return
    files = sorted(root.rglob("*.jsonl"))
    if max_files:
        files = files[:max_files]
    for path in files:
        conv = _parse_file(path)
        if conv is not None:
            yield conv


def _parse_file(path: Path) -> Conversation | None:
    session_id = ""
    cwd = ""
    title = ""
    messages: list[Message] = []
    seen_ids: set[str] = set()

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            if not any(
                marker in line
                for marker in ('"type":"user"', '"type":"assistant"', '"type":"custom-title"')
            ):
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue

            session_id = session_id or str(obj.get("sessionId") or "")
            cwd = cwd or str(obj.get("cwd") or "")
            kind = obj.get("type")

            if kind == "custom-title":
                value = obj.get("customTitle")
                if isinstance(value, str) and value.strip():
                    title = value.strip()
                continue

            if kind not in {"user", "assistant"}:
                continue
            if obj.get("isSidechain"):
                continue

            message = obj.get("message") or {}
            if not isinstance(message, dict):
                continue
            role = message.get("role") or kind
            if role not in {"user", "assistant"}:
                continue
            if role == "user" and obj.get("isMeta"):
                continue

            text = strip_tags(text_from_content(message.get("content")))
            text = _AUTO_MODE_NOTICE_RE.sub("", text).strip()
            if is_noise_text(text):
                continue
            if text.startswith(_SKIP_PREFIXES):
                continue
            if role == "user" and text.startswith("[Request interrupted"):
                continue
            if role == "user" and text.startswith("/") and " " not in text and len(text) <= 40:
                continue

            message_id = str(obj.get("uuid") or f"{session_id or path.stem}:{line_number}")
            if message_id in seen_ids:
                continue
            seen_ids.add(message_id)

            model = message.get("model")
            if model in {"<synthetic>", "synthetic"}:
                model = None

            messages.append(
                Message(
                    source=SOURCE,
                    source_id=session_id or path.stem,
                    message_id=message_id,
                    role=role,
                    text=text,
                    ts=parse_iso(obj.get("timestamp")),
                    model=str(model) if model else None,
                    project=cwd or path.parent.name,
                )
            )

    if not any(msg.role == "user" for msg in messages):
        return None

    first_user = next((msg.text for msg in messages if msg.role == "user"), "")
    if not title:
        title = first_user[:60]
    model = next((msg.model for msg in reversed(messages) if msg.role == "assistant" and msg.model), None)
    return Conversation(
        source=SOURCE,
        source_id=session_id or path.stem,
        title=title,
        project=cwd or path.parent.name,
        model=model,
        messages=messages,
    )
