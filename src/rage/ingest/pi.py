from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import from_epoch, is_noise_text, parse_iso, strip_tags, text_from_content

SOURCE = "pi"
_ATTACHED_CONTEXT = re.compile(
    r'<(?P<tag>skill|file)\s+[^>]*\b(?:location|path|name)="[^"]*"[^>]*>.*?</(?P=tag)>',
    re.DOTALL,
)


def default_root() -> Path:
    if root := os.environ.get("PI_CODING_AGENT_SESSION_DIR"):
        return Path(root).expanduser()
    agent = os.environ.get("PI_CODING_AGENT_DIR")
    return (Path(agent).expanduser() if agent else Path.home() / ".pi" / "agent") / "sessions"


def _active_branch(entries: list[dict]) -> list[dict]:
    by_id = {}
    for entry in entries:
        ident = entry.get("id")
        if not isinstance(ident, str) or not ident or ident in by_id or "parentId" not in entry:
            raise ValueError("Pi 会话的树结构不完整")
        by_id[ident] = entry

    active = []
    seen = set()
    ident = next(reversed(by_id), None)
    while ident is not None:
        if not isinstance(ident, str) or ident not in by_id or ident in seen:
            raise ValueError("Pi 会话的当前分支有断链或循环")
        seen.add(ident)
        entry = by_id[ident]
        active.append(entry)
        ident = entry["parentId"]
    return active[::-1]


def _parse(path: Path) -> Conversation | None:
    with path.open(encoding="utf-8") as handle:
        rows = (json.loads(line) for line in handle if line.strip())
        header = next(rows, None)
        if not isinstance(header, dict) or header.get("type") != "session":
            return None
        key = header.get("id")
        if not isinstance(key, str) or not key or not isinstance(header.get("cwd"), str):
            return None
        version = header.get("version")
        if version is None and not all(k in header for k in ("modelId", "provider")):
            return None
        if version not in (None, 1, 2, 3):
            raise ValueError("未支持的 Pi 会话版本")
        entries = list(rows)
    if any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("Pi 会话包含无效记录")
    legacy = version in (None, 1)
    if not legacy:
        entries = _active_branch(entries)

    # Pi forks copy prior entries with original timestamps into a new session
    # with a fresh header. Do not follow the header path or count the copies.
    forked_at = parse_iso(header.get("timestamp")) if header.get("parentSession") else None
    if header.get("parentSession") and forked_at is None:
        raise ValueError("Pi 分支文件缺少有效的创建时间")

    conv = Conversation(SOURCE, key, project=header["cwd"])
    for index, entry in enumerate(entries):
        if entry.get("type") == "session_info":
            if isinstance(entry.get("name"), str):
                conv.title = entry["name"]
            continue
        if entry.get("type") != "message":
            continue
        msg = entry.get("message")
        if not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant"):
            continue
        role = msg["role"]
        if role == "assistant" and msg.get("stopReason") == "error":
            continue
        ts = parse_iso(entry.get("timestamp"))
        if ts is None and isinstance(msg.get("timestamp"), (int, float)):
            ts = from_epoch(msg["timestamp"] / 1000)
        if forked_at is not None and (ts is None or ts <= forked_at):
            continue
        text = text_from_content(msg.get("content"))
        if role == "user":
            text = _ATTACHED_CONTEXT.sub(" ", text)
        text = strip_tags(text)
        if is_noise_text(text):
            continue
        model = msg.get("model") if role == "assistant" else None
        conv.messages.append(
            Message(SOURCE, key, f"legacy-{index}" if legacy else entry["id"], role,
                    text, ts, model if isinstance(model, str) else None, conv.project)
        )
    return conv if any(message.role == "user" for message in conv.messages) else None


def iter_conversations(root: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    root = Path(root).expanduser()
    if not root.is_dir():
        raise ValueError("Pi 会话路径应为目录")
    paths = sorted(p for p in root.rglob("*.jsonl") if p.is_file() and not p.is_symlink())
    bad = 0
    first_error = ""
    for path in paths[:max_files]:
        try:
            conv = _parse(path)
        except (OSError, ValueError) as exc:
            bad += 1
            first_error = first_error or f"{path.name}: {exc}"
            continue
        if conv is not None:
            yield conv
    if bad:
        # Scan the good files too, but keep previously imported data on --reset.
        raise ValueError(f"{bad} 个 Pi 会话未完整读取（{first_error}）")
