from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterator

from ..models import Conversation, Message
from ..text import from_epoch, is_noise_text, strip_tags, text_from_content

SOURCE = "qoder"


def iter_conversations(path: str | Path, max_files: int | None = None) -> Iterator[Conversation]:
    uri = Path(path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")  # Read sessions and messages from the same SQLite snapshot.
        sessions = db.execute(
            """
            SELECT session_id, title, cwd, model FROM chat_sessions
            WHERE session_kind = 'standard' AND deleted_at IS NULL
            ORDER BY session_id LIMIT ?
            """,
            (max_files if max_files is not None else -1,),
        )
        for session in sessions:
            conv = Conversation(
                SOURCE, session["session_id"], session["title"], session["cwd"], session["model"]
            )
            for row in db.execute(
                """
                SELECT message_id, role, payload_json, created_at FROM chat_session_messages
                WHERE session_id = ? AND (is_compaction_boundary IS NULL OR is_compaction_boundary = 0)
                  AND ((role = 'user' AND source = 'host-projection' AND status = 'completed')
                    OR (role = 'assistant' AND source = 'sdk-projection'
                        AND status IN ('completed', 'interrupted')))
                ORDER BY sequence, message_id
                """,
                (conv.source_id,),
            ):
                payload = json.loads(row["payload_json"])
                text = strip_tags(text_from_content(payload.get("parts")))
                if is_noise_text(text):
                    continue
                conv.messages.append(
                    Message(
                        SOURCE, conv.source_id, row["message_id"], row["role"], text,
                        from_epoch(row["created_at"] / 1000), project=conv.project,
                    )
                )
            if any(message.role == "user" for message in conv.messages):
                yield conv
