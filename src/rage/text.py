from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any

_TAG_NAMES = (
    "system-reminder|command-name|command-message|command-args|"
    "local-command-stdout|local-command-stderr|bash-input|bash-stdout|bash-stderr|"
    "user-prompt-submit-hook|task-notification|tool-use|tool-result|"
    "environment_context|app-context|multi_agent_role|multi_agent_mode|"
    "codex_apps_client_time_context|command_sessions"
)
_TAG_RE = re.compile(
    rf"<(?P<tag>{_TAG_NAMES})(?:\s[^>]*)?>.*?</(?P=tag)>", re.IGNORECASE | re.DOTALL
)
_PASTED_RE = re.compile(
    r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", re.IGNORECASE | re.DOTALL
)
_IMAGE_RE = re.compile(r"<image\b[^>]*>.*?</image>", re.IGNORECASE | re.DOTALL)
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_PATH_RE = re.compile(
    r"(?:/Users|/home|/var|/tmp|/private|[A-Za-z]:\\\\)[^\s，。；;、）)\]]{0,200}"
)

NOISE_USER_TEXTS = {
    "[request interrupted by user]",
    "[request interrupted by user for tool use]",
    "[request interrupted by user for tool use] ",
}


def parse_iso(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def from_epoch(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def strip_tags(value: Any) -> str:
    """Remove known harness-injected tags but keep the user's own text."""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = _PASTED_RE.sub(" ", text)
    text = _IMAGE_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text


def clean_text(value: Any) -> str:
    """Strip harness tags, code blocks, inline code and URLs for scoring.

    The code is stripped because a user pasting a stack trace should not make
    the profanity detector fire on a random token. The original text stays in
    the source log; this is only the text used for scoring.
    """
    text = strip_tags(value)
    text = _CODE_FENCE_RE.sub(" ", text)
    text = _INLINE_CODE_RE.sub(" ", text)
    text = _URL_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text


def text_from_content(content: Any) -> str:
    """Extract visible text from a Claude/Codex style content field."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    pieces: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type in {"text", "input_text", "output_text"}:
            value = block.get("text")
            if isinstance(value, str) and value:
                pieces.append(value)
    return "\n".join(pieces)


def is_noise_text(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return True
    if stripped.lower() in NOISE_USER_TEXTS:
        return True
    # A message made only of XML-ish harness tags carries no human content.
    without_tags = re.sub(r"<[^>]+>", "", stripped).strip()
    if not without_tags and stripped.startswith("<"):
        return True
    return False


# Markers for prompts that ask the model to write fiction. The emotional words
# in a chapter outline ("麻了", "气死", "闭嘴") belong to the characters, not to
# the user's feeling about the model. A message that also blames the model's
# output ("你写的…") is kept, because that is real frustration with the reply.
_CREATIVE_MARKERS = (
    "下一章",
    "上一章",
    "这一章",
    "新的一章",
    "第一章",
    "第二章",
    "第三章",
    "第四章",
    "第五章",
    "第六章",
    "写一章",
    "续写",
    "接着写",
    "继续写",
    "写下去",
    "番外",
    "大纲",
    "人设",
    "角色设定",
    "文笔",
    "写作风格",
    "写作范式",
    "重点写h",
    "h部分",
    "床戏",
    "肉文",
    "小说",
    "剧情",
    "章节",
    "对白",
    "感情线",
    "世界观",
    "信息素",
    "发情期",
    "不用写",
)
_AI_BLAME_MARKERS = (
    "你写的",
    "你生成",
    "你输出",
    "你续写",
    "你改的",
    "你做的",
    "你搞的",
    "你给我写",
)
_CREATIVE_HEAD_MARKERS = ("下一章", "上一章", "第一章", "续写", "接着写", "继续写")

_HTML_TAG_RE = re.compile(
    r"<(?:/?)(?:div|span|p|table|thead|tbody|tr|td|th|html|body|head|h[1-6]|ul|ol|li|"
    r"script|style|a|img|br)\b",
    re.IGNORECASE,
)
_BULLET_RE = re.compile(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+\S")
_TABLE_ROW_RE = re.compile(r"(?m)^\s*\|.*\|\s*$")


def looks_like_creative_writing(text: str) -> bool:
    if not text:
        return False
    lowered = text.lower()
    if any(marker in text for marker in _AI_BLAME_MARKERS):
        return False
    hits = sum(1 for marker in _CREATIVE_MARKERS if marker in lowered)
    # "abo" is a genre tag, but a plain substring search would also hit the
    # English words "about", "above" and "abort".
    if re.search(r"(?<![a-z])abo(?![a-z])", lowered):
        hits += 1
    if hits >= 2:
        return True
    if hits and text.startswith(_CREATIVE_HEAD_MARKERS):
        return True
    if hits and ("写作范式" in text or "文笔" in text) and len(text) > 300:
        return True
    return False


def looks_like_pasted_document(text: str) -> bool:
    """HTML, long bullet lists and tables are pasted material, not a rant."""
    if not text:
        return False
    if len(_HTML_TAG_RE.findall(text)) >= 3:
        return True
    if len(_BULLET_RE.findall(text)) >= 5:
        return True
    if len(_TABLE_ROW_RE.findall(text)) >= 3:
        return True
    if text.count("```") >= 2 and len(text) > 600:
        return True
    return False


def redact(value: str | None) -> str:
    """Mask contact details and local paths before text leaves the CLI."""
    if not value:
        return ""
    text = _EMAIL_RE.sub("[邮箱]", value)
    text = _URL_RE.sub("[链接]", text)
    text = _PATH_RE.sub("[路径]", text)
    text = _PHONE_RE.sub("[电话]", text)
    return text


def normalize_for_repeat(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w一-鿿]+", "", text)
    return text[:4000]


def similarity(a: str, b: str) -> float:
    a_norm = normalize_for_repeat(a)
    b_norm = normalize_for_repeat(b)
    if len(a_norm) < 15 or len(b_norm) < 15:
        return 0.0
    return SequenceMatcher(None, a_norm, b_norm).ratio()


def week_start_for(value: datetime | None) -> str | None:
    if value is None:
        return None
    local = value.astimezone()
    start = local.date() - timedelta(days=local.weekday())
    return start.isoformat()


def local_date(value: datetime | None) -> date | None:
    if value is None:
        return None
    return value.astimezone().date()


def shorten(text: str | None, limit: int = 180) -> str:
    if not text:
        return ""
    text = _WS_RE.sub(" ", text).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"
