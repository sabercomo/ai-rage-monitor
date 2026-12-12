from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import is_noise_text, parse_iso, strip_tags, text_from_content

SOURCE = "codex"

_FILES_PREAMBLE = "# Files mentioned by the user:"
_REQUEST_MARKER = "## My request:"
_INJECTED_PREFIXES = (
    "# AGENTS.md instructions",
    "<environment_context>",
    "<user_instructions>",
    "<app-context>",
    "<multi_agent",
    "<codex_apps",
    "<command_sessions>",
    "# Codex desktop context",
)
_INTERNAL_LINE_RE = re.compile(r"^::[\w-]+(?:\{.*\})?\s*$")
_DEDUPE_WS_RE = re.compile(r"\s+")


def iter_conversations(home: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    home = Path(home).expanduser()
    if not home.exists():
        return
    files: list[Path] = []
    for sub in ("sessions", "archived_sessions"):
        root = home / sub
        if root.exists():
            files.extend(sorted(root.rglob("rollout-*.jsonl")))
    files = sorted(set(files))
    if max_files:
        files = files[:max_files]
    for path in files:
        conv = _parse_file(path)
        if conv is not None:
            yield conv


def _visible_assistant_text(text: str) -> str:
    lines = [line for line in text.splitlines() if not _INTERNAL_LINE_RE.match(line.strip())]
    return strip_tags("\n".join(lines))


def _strip_user_preamble(text: str) -> str:
    """Drop Codex's attached-file header and keep only the user's request."""
    stripped = text.lstrip()
    if not stripped.startswith(_FILES_PREAMBLE):
        return stripped
    index = stripped.find(_REQUEST_MARKER)
    if index >= 0:
        return stripped[index + len(_REQUEST_MARKER) :].lstrip()
    # No explicit request marker: drop the first header paragraph.
    _, _, rest = stripped.partition("\n\n")
    return rest.lstrip() or stripped


def _is_user_kind(kinds: list[str], metadata: dict) -> bool:
    if "user.text" in kinds:
        return True
    for item in metadata.get("content_item_metadata") or []:
        if isinstance(item, dict) and (item.get("provenance") or {}).get("type") == "user":
            return True
    return False


def _parse_file(path: Path) -> Conversation | None:
    session_id = ""
    cwd = ""
    current_model: str | None = None
    turn_models: dict[str, str] = {}
    messages: list[Message] = []
    seen_users: set[tuple[str, str]] = set()
    seen_ids: set[str] = set()
    line_number = 0

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            if not any(
                marker in line
                for marker in ('"session_meta"', '"turn_context"', '"response_item"', '"event_msg"')
            ):
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            kind = obj.get("type")
            payload = obj.get("payload") or {}
            if not isinstance(payload, dict):
                continue

            if kind == "session_meta":
                session_id = str(payload.get("id") or payload.get("session_id") or session_id)
                cwd = str(payload.get("cwd") or cwd)
                continue

            if kind == "turn_context":
                model = payload.get("model")
                turn_id = str(payload.get("turn_id") or "")
                if model:
                    current_model = str(model)
                    if turn_id:
                        turn_models[turn_id] = current_model
                continue

            metadata = payload.get("internal_chat_message_metadata_passthrough") or {}
            if not isinstance(metadata, dict):
                metadata = {}
            turn_id = str(metadata.get("turn_id") or "")
            model = turn_models.get(turn_id) or current_model
            kinds = metadata.get("content_item_kinds") or []
            if not isinstance(kinds, list):
                kinds = []

            if kind == "response_item" and payload.get("type") == "message":
                role = payload.get("role")
                if role not in {"user", "assistant"}:
                    continue
                text = text_from_content(payload.get("content"))
                if role == "assistant":
                    text = _visible_assistant_text(text)
                else:
                    text = _strip_user_preamble(strip_tags(text))
                if is_noise_text(text):
                    continue
                if role == "user":
                    if not _is_user_kind(kinds, metadata):
                        if kinds:
                            continue
                        if text.startswith(_INJECTED_PREFIXES):
                            continue
                    dedupe = (str(obj.get("timestamp") or ""), _DEDUPE_WS_RE.sub(" ", text))
                    if dedupe in seen_users:
                        continue
                    seen_users.add(dedupe)
                message_id = str(payload.get("id") or f"{session_id or path.stem}:{line_number}")
                if message_id in seen_ids:
                    continue
                seen_ids.add(message_id)
                messages.append(
                    Message(
                        source=SOURCE,
                        source_id=session_id or path.stem,
                        message_id=message_id,
                        role=role,
                        text=text,
                        ts=parse_iso(obj.get("timestamp")),
                        model=model,
                        project=cwd or None,
                    )
                )
                continue

            if kind == "event_msg" and payload.get("type") == "user_message":
                text = _strip_user_preamble(strip_tags(payload.get("message")))
                if is_noise_text(text) or text.startswith(_INJECTED_PREFIXES):
                    continue
                dedupe = (str(obj.get("timestamp") or ""), _DEDUPE_WS_RE.sub(" ", text))
                if dedupe in seen_users:
                    continue
                seen_users.add(dedupe)
                message_id = str(payload.get("id") or f"{session_id or path.stem}:event:{line_number}")
                if message_id in seen_ids:
                    continue
                seen_ids.add(message_id)
                messages.append(
                    Message(
                        source=SOURCE,
                        source_id=session_id or path.stem,
                        message_id=message_id,
                        role="user",
                        text=text,
                        ts=parse_iso(obj.get("timestamp")),
                        model=model,
                        project=cwd or None,
                    )
                )

    if not any(msg.role == "user" for msg in messages):
        return None

    title = next((msg.text for msg in messages if msg.role == "user"), "")[:60]
    return Conversation(
        source=SOURCE,
        source_id=session_id or path.stem,
        title=title,
        project=cwd or None,
        model=current_model,
        messages=messages,
    )
