from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class Message:
    source: str
    source_id: str
    message_id: str
    role: str
    text: str
    ts: datetime | None = None
    model: str | None = None
    project: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    prev_assistant_text: str | None = None
    prev_assistant_model: str | None = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}:{self.message_id}"


@dataclass(slots=True)
class Conversation:
    source: str
    source_id: str
    title: str = ""
    project: str | None = None
    model: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    messages: list[Message] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"
