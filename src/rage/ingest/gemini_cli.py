from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import is_noise_text, parse_iso, strip_tags

SOURCE = "gemini_cli"


def default_root() -> Path:
    home = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()).expanduser()
    return home / (".cache/.gemini" if os.environ.get("SANDBOX") == "sandbox-exec" else ".gemini") / "tmp"


def _messages(rows: list) -> dict[str, dict]:
    return {row["id"]: row for row in rows
            if isinstance(row, dict) and isinstance(row.get("id"), str)}


def _replay(path: Path) -> tuple[dict, dict[str, dict]]:
    with path.open(encoding="utf-8") as stream:
        if path.suffix == ".json":
            data = json.load(stream)
            if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
                raise ValueError("Gemini CLI JSON 缺少会话记录")
            return data, _messages(data["messages"])

        lines = (json.loads(line) for line in stream if line.strip())
        data = next(lines, None)
        if not isinstance(data, dict):
            raise ValueError("Gemini CLI JSONL 缺少会话头")
        messages = _messages(data.get("messages") or [])
        for row in lines:
            if not isinstance(row, dict):
                raise ValueError("Gemini CLI 含非对象记录")
            if isinstance(rewind := row.get("$rewindTo"), str):
                ids = list(messages)
                messages = {ident: messages[ident] for ident in ids[:ids.index(rewind)]} \
                    if rewind in messages else {}
            elif isinstance(patch := row.get("$patch"), dict):
                for update in [patch, *(patch.get("updates") or [])]:
                    if isinstance(update, dict) and isinstance(ident := update.get("id"), str):
                        if ident in messages and "content" in update:
                            messages[ident]["content"] = update["content"]
                for ident in patch.get("removeIds") or []:
                    if isinstance(ident, str):
                        messages.pop(ident, None)
                # The recorder moves listed entries to the end, in the new order.
                for ident in patch.get("orderIds") or []:
                    if isinstance(ident, str) and ident in messages:
                        messages[ident] = messages.pop(ident)
            elif isinstance(update := row.get("$set"), dict):
                data.update((key, update[key]) for key in ("kind", "lastUpdated", "summary", "directories")
                            if key in update)
                if isinstance(update.get("messages"), list):
                    messages = _messages(update["messages"])
            elif isinstance(ident := row.get("id"), str):
                messages[ident] = row
    return data, messages


def _parts(value) -> list:
    return value if isinstance(value, list) else [value]


def _text(parts: list) -> str:
    texts = []
    for part in parts:
        if isinstance(part, str):
            texts.append(part)
        elif isinstance(part, dict) and isinstance(part.get("text"), str):
            if not (part.get("thought") or "functionCall" in part or "functionResponse" in part):
                texts.append(part["text"])
    return "\n".join(texts)


def _conversation(data: dict, messages: dict[str, dict]) -> Conversation | None:
    ident, project_hash = data.get("sessionId"), data.get("projectHash")
    if not (isinstance(ident, str) and ident and isinstance(project_hash, str) and project_hash):
        raise ValueError("Gemini CLI 会话标识缺失")
    if data.get("kind") not in (None, "main"):
        return None
    conv = Conversation(SOURCE, ident, title=data.get("summary") or "")
    for key, msg in messages.items():
        kind = msg.get("type")
        if kind not in ("user", "gemini", "model"):
            continue
        role = "user" if kind == "user" else "assistant"
        raw = _parts(msg.get("content"))
        if role == "user":
            # Gemini stores tool responses using the user role at the API boundary.
            if any(isinstance(p, dict) and ("functionResponse" in p or "functionCall" in p)
                   for p in raw):
                continue
            if _text(raw).lstrip().startswith(("/", "?", "<session_context>", "<hook_context>")):
                continue
        visible = msg.get("displayContent") if role == "user" else None
        text = strip_tags(_text(_parts(visible) if visible is not None else raw))
        if is_noise_text(text):
            continue
        model = msg.get("model") if role == "assistant" else None
        conv.messages.append(Message(SOURCE, ident, key, role, text, parse_iso(msg.get("timestamp")),
                                     model if isinstance(model, str) else None))
    return conv if any(m.role == "user" for m in conv.messages) else None


def iter_conversations(root: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    root = Path(root).expanduser()
    # Standard directory plus explicit chats directory/file, not nested subagents.
    paths = [root] if root.is_file() else sorted({*root.glob("*/chats/session-*"), *root.glob("session-*")})
    paths = [p for p in paths if p.suffix in (".json", ".jsonl") and p.is_file() and not p.is_symlink()]
    selected = {}
    errors = []
    for path in paths[:max_files]:
        try:
            data, messages = _replay(path)
            conv = _conversation(data, messages)
        except (OSError, ValueError, TypeError) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if conv is None:
            continue
        # An upgraded session can exist as both .json and .jsonl.
        priority = (str(data.get("lastUpdated") or ""), path.suffix == ".jsonl")
        if conv.source_id not in selected or selected[conv.source_id][0] < priority:
            selected[conv.source_id] = (priority, conv)
    for _, conv in selected.values():
        yield conv
    if errors:
        raise ValueError(f"{len(errors)} 个 Gemini CLI 会话未完整读取（{errors[0]}）")
