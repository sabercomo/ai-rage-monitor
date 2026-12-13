from __future__ import annotations

import json
import shutil
import subprocess
from contextlib import closing
from pathlib import Path
from typing import Iterable, Iterator

from ..models import Conversation, Message
from ..text import from_epoch, is_noise_text, strip_tags, text_from_content

SOURCE = "deepseek_harness"
FILENAME = "session.v4.jsonl.zstd"

# Older Python versions can use a pre-existing local decoder. Node's usual
# stream/sync API stops at the first frame; v4 logs append many zstd frames.
_NODE_DECODER = """
const fs = require('node:fs'), zlib = require('node:zlib');
const { once } = require('node:events');
(async () => {
    // Node also reports success on truncated input. Give it one extra byte:
    // a complete last frame stops before it, an incomplete one cannot.
    const input = Buffer.concat([fs.readFileSync(process.argv[1]), Buffer.alloc(1)]);
    const end = input.length - 1;
    for (let offset = 0; offset < end;) {
        const {buffer, engine} = zlib.zstdDecompressSync(input.subarray(offset),
            {info:true, maxOutputLength:64 * 1024 * 1024});
        offset += engine.bytesWritten;
        if (!engine.bytesWritten || offset > end) throw new Error('incomplete zstd frame');
        if (!process.stdout.write(buffer)) await once(process.stdout, 'drain');
    }
})().catch(() => { process.exitCode = 1; });
"""


def _lines(path: Path) -> Iterator[str]:
    try:
        from compression import zstd
    except ImportError:
        zstd = None
    if zstd is not None:
        with zstd.open(path, "rt", encoding="utf-8") as stream:
            yield from stream
        return

    if command := shutil.which("zstd"):
        argv = [command, "-dc", "--", str(path)]
    elif node := (
        shutil.which("node") or shutil.which(str(Path.home() / ".local/bin/node"))
        or shutil.which("/opt/homebrew/bin/node") or shutil.which("/usr/local/bin/node")
    ):
        argv = [node, "-e", _NODE_DECODER, "--", str(path)]
    else:
        raise ValueError("DeepSeek Harness 需要 Python 3.14+、本机 zstd 或支持 zstd 的 Node.js")
    with subprocess.Popen(
        argv, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        with process.stdout as stream:
            yield from stream
        if process.wait() != 0:
            raise ValueError("DeepSeek Harness 解压失败：检查会话文件和本机 zstd 支持")


def _parse(lines: Iterable[str]) -> Conversation | None:
    records = (json.loads(line) for line in lines if line.strip())
    header = next(records, {})
    if header.get("type") != "session" or header.get("version") != 4 or not header.get("id"):
        raise ValueError("DeepSeek Harness 会话缺少有效的 v4 文件头")
    conv = Conversation(SOURCE, header["id"], project=header.get("cwd"))
    excluded = header.get("isSeeded") or header.get("delegationDepth", 0) != 0
    seen = set()
    for record in records:
        # Consume the entire stream even for ignored sessions to catch corruption.
        if excluded:
            continue
        kind, data = record.get("type"), record.get("data") or {}
        if kind == "session/title":
            conv.title = data.get("title") or conv.title
            continue
        if kind == "user/message":
            msg, role, origin = data, "user", "user"
        elif kind == "assistant/message":
            msg, role, origin = data.get("message") or {}, "assistant", "model"
        else:
            continue
        source = msg.get("source") or {}
        ident = msg.get("id")
        if msg.get("role") != role or source.get("kind") != origin or not ident or ident in seen:
            continue
        text = strip_tags(text_from_content(msg.get("content")))
        if is_noise_text(text):
            continue
        seen.add(ident)
        ts = record["time"] / 1000 if isinstance(record.get("time"), (int, float)) else None
        conv.messages.append(
            Message(SOURCE, conv.source_id, ident, role, text, from_epoch(ts),
                    source.get("model") if role == "assistant" else None, conv.project)
        )
    return conv if any(m.role == "user" for m in conv.messages) else None


def iter_conversations(root: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    files = sorted(Path(root).expanduser().rglob(FILENAME))
    for path in files[:max_files]:
        try:
            with closing(_lines(path)) as lines:
                conv = _parse(lines)
        except (EOFError, OSError, ValueError) as exc:
            raise ValueError(f"{path.parent.name}/{path.name}: {exc}") from exc
        if conv is not None:
            yield conv
