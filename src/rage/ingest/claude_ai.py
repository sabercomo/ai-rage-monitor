from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import is_noise_text, parse_iso, strip_tags, text_from_content

SOURCE = "claude_ai"


def iter_conversations(path: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    path = Path(path).expanduser()
    if not path.exists():
        return
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        return
    for conv_data in data[: max_files or len(data)]:
        conv = _parse_conversation(conv_data)
        if conv is not None:
            yield conv


def _parse_conversation(conv_data: dict) -> Conversation | None:
    if not isinstance(conv_data, dict):
        return None
    source_id = str(conv_data.get("uuid") or conv_data.get("id") or "")
    if not source_id:
        return None
    messages: list[Message] = []
    raw_messages = conv_data.get("chat_messages") or []
    if not isinstance(raw_messages, list):
        return None

    ordered = sorted(
        (m for m in raw_messages if isinstance(m, dict)),
        key=lambda m: str(m.get("created_at") or m.get("updated_at") or ""),
    )
    for index, item in enumerate(ordered):
        sender = item.get("sender")
        role = "user" if sender == "human" else "assistant" if sender == "assistant" else None
        if role is None:
            continue
        text = strip_tags(item.get("text") or text_from_content(item.get("content")))
        if is_noise_text(text):
            continue
        message_id = str(item.get("uuid") or f"{source_id}:{index}")
        messages.append(
            Message(
                source=SOURCE,
                source_id=source_id,
                message_id=message_id,
                role=role,
                text=text,
                ts=parse_iso(item.get("created_at") or item.get("updated_at")),
                model=None,
                project=None,
            )
        )

    if not any(msg.role == "user" for msg in messages):
        return None
    title = str(conv_data.get("name") or "").strip()
    if not title:
        title = next((msg.text for msg in messages if msg.role == "user"), "")[:60]
    return Conversation(
        source=SOURCE,
        source_id=source_id,
        title=title,
        project=None,
        model=None,
        messages=messages,
    )
