from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import from_epoch, is_noise_text, strip_tags

SOURCE = "chatgpt"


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


def _text_from_parts(content: dict) -> str:
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        return ""
    pieces = [part for part in parts if isinstance(part, str) and part]
    return "\n".join(pieces)


def _current_chain(mapping: dict, current_node: str | None) -> list[str]:
    if not isinstance(mapping, dict):
        return []
    node_id = current_node
    if not node_id or node_id not in mapping:
        leaf = max(
            (
                (str(node.get("message", {}).get("create_time") or 0), key)
                for key, node in mapping.items()
                if isinstance(node, dict)
                and isinstance(node.get("message"), dict)
                and not (node.get("children") or [])
            ),
            default=None,
        )
        node_id = leaf[1] if leaf else None
    chain: list[str] = []
    seen: set[str] = set()
    while node_id and node_id in mapping and node_id not in seen:
        seen.add(node_id)
        chain.append(node_id)
        node_id = mapping[node_id].get("parent")
    chain.reverse()
    return chain


def _parse_conversation(conv_data: dict) -> Conversation | None:
    if not isinstance(conv_data, dict):
        return None
    source_id = str(conv_data.get("id") or conv_data.get("conversation_id") or "")
    mapping = conv_data.get("mapping") or {}
    if not source_id or not isinstance(mapping, dict):
        return None
    chain = _current_chain(mapping, conv_data.get("current_node"))
    messages: list[Message] = []
    for index, node_id in enumerate(chain):
        node = mapping.get(node_id) or {}
        message = node.get("message") if isinstance(node, dict) else None
        if not isinstance(message, dict):
            continue
        author = message.get("author") or {}
        role = author.get("role") if isinstance(author, dict) else None
        if role not in {"user", "assistant"}:
            continue
        metadata = message.get("metadata") or {}
        if isinstance(metadata, dict) and metadata.get("is_visually_hidden_from_conversation"):
            continue
        content = message.get("content") or {}
        text = strip_tags(_text_from_parts(content))
        if is_noise_text(text):
            continue
        model = metadata.get("model_slug") if isinstance(metadata, dict) else None
        messages.append(
            Message(
                source=SOURCE,
                source_id=source_id,
                message_id=str(message.get("id") or node_id),
                role=role,
                text=text,
                ts=from_epoch(message.get("create_time")),
                model=str(model) if model else None,
                project=None,
            )
        )

    if not any(msg.role == "user" for msg in messages):
        return None
    title = str(conv_data.get("title") or "").strip()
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
