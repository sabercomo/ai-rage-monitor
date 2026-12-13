"""Feedback attribution. No model loading, network access or text storage in the scorer."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from .text import clean_text

# Rater input follows the three-turn scheme from THU-KEG/WildReward,
# collect_rm_data/01.gen_action.py (Apache-2.0). Evidence must come from
# the latest turn, not from an inferred grade for the assistant's answer.
Context = tuple[str, str, str]
Reviewer = Callable[[Context], bool | None]
REVIEW_VERSION = "qwen3-1.7b-wildreward-v1"


def context(user: str | None, assistant: str | None, text: str) -> Context:
    def cut(value: str | None, size: int) -> str:
        t = clean_text(value or "")
        return t if len(t) <= size else t[:size // 2] + "…" + t[-size // 2:]

    return cut(user, 80), cut(assistant, 140), cut(text, 196)


def digest(turn: Context) -> str:
    return hashlib.sha256(json.dumps(turn, ensure_ascii=False).encode()).hexdigest()


def cached_reviewer(conn: sqlite3.Connection) -> Reviewer | None:
    """Only an explicit offline calibration creates this table; absence is normal."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='feedback_cache'").fetchone():
        return None

    def review(turn: Context) -> bool | None:
        row = conn.execute(
            "SELECT verdict FROM feedback_cache WHERE version=? AND digest=?",
            (REVIEW_VERSION, digest(turn)),
        ).fetchone()
        return None if not row or row[0] is None else bool(row[0])

    return review


# These are context checks, not new standalone keywords or global weights.
# A mismatch requires both an action and a violated constraint or an explicit
# complaint about the assistant. Imperatives ("别删了") are not evidence.
_VIOLATION = re.compile(
    r"你(?:刚才|刚刚|之前|前面|刚|又)?(?:把|将)[^。！？\n]{0,30}(?:保留|不能删|别动|不要动)"
    r"[^。！？\n]{0,16}(?:删|改|覆盖|清空|移除)(?:掉|坏|光)?了"
    r"|你又漏了.{0,8}(?:要求|条件|限制)|没按我(?:说|要求|给出|指定)的.{0,12}(?:做|改|写)"
    r"|你(?:明明|刚刚?|之前)?[^。！？\n]{0,8}(?:答应|说好|承诺)[^。！？\n]{0,24}"
    r"(?:怎么|结果|却|反而)[^。！？\n]{0,18}(?:删|覆盖|清空|弄丢|改坏|改掉)(?:掉|光)?了"
    r"|你(?:刚才|刚刚|之前|前面|刚|又)?(?:写|算|答|做|理解|改)错了(?!吗|没)"
    r"|你(?:刚才|前面|之前)(?:写|算|答|做)错的.{0,12}(?:纠正|修正)"
    r"|(?:真厉害|真棒|真行|可真行)[，,。！\s]+(?:你)?又[^。！？\n]{0,20}(?:改坏|弄坏|搞砸|删掉)了"
)
_APPROVAL = re.compile(r"太好了|太棒了|真不错|真厉害|很满意|谢谢|完美|好耶|终于(?:好了|成功了)|搞定了")
_REQUEST = {"重写", "重新写", "再来一遍", "重新来", "再看一遍", "再说一遍"}
_FAULT = re.compile(r"写错|漏了|失败了|做错|太差|太烂|说过|乱改|根本|没按|没让|又把|还是不|不满意|没做到")


def violation(text: str) -> str | None:
    match = _VIOLATION.search(text)
    if not match or re.search(r"(?:假如|如果|万一|假设|例如|[“「『\x22])[^。！？]*$", text[:match.start()]):
        return None
    return match.group()


def non_complaint(text: str, matches: dict[str, list[str]]) -> str | None:
    words = {
        hit
        for key, hits in matches.items() if key != "punctuation"
        for hit in hits if not hit.startswith("similarity:") and not re.fullmatch(r"[?？]+", hit)
    }
    if words and words <= {"搞错", "弄错", "改错"} and re.search(r"我(?:自己|本人)(?:搞错|弄错|改错)", text):
        return "self_correction"
    if words <= {"生气", "烦", "失望"} and re.search(r"(?:别|没|不|不要)(?:再|太)?(?:生气|烦|失望)", text):
        return "routine"
    if words - _REQUEST or _FAULT.search(text):
        return None
    if re.search(r"开个玩笑|逗你玩|哈哈哈|笑死我了", text) and not words:
        return "banter"
    if _APPROVAL.search(text) and not re.search(r"但是|可是|怎么|结果|然而|又|居然|并不|哪里|不是", text):
        return "approval"
    if words and not re.search(r"又|还是|重新写了|你写的|你做的|怎么|为什么|到底", text):
        return "routine"
    return None


def repair_evidence(text: str, previous: str | None, challenge: bool) -> str | None:
    """A semantic vote can only corroborate an observable repair or challenge."""
    if not previous or not previous.strip() or len(text) > 196:
        return None
    if re.search(r"^(?:如果|假如|请问|帮我|能不能帮|如何|假设|例如)|[“「『\x22]", text):
        return None
    if re.search(r"想了解|解释一下|什么意思|请教|记得我|我(?:还是)?没(?:理解|明白)|还能不能", text):
        return None
    # Only consider ambiguous frustration when there is *also* concrete
    # evidence of a missed request. A continuation or a question is not enough.
    match = re.search(
        r"你(?:又|还|怎么|为什么|明明|刚刚|刚才|之前|不是|到底|没|漏|把我)"
        r"|不是(?:让你|叫你|说了|说好)|我(?:只让|没让|要的是|明明|刚才说)"
        r"|(?:还是|根本)(?:没|不行|一样)|怎么(?:又|还)|第[三四五六七八九十3-9](?:遍|次)了"
        r"|又(?:把|漏|改坏|没)|没按(?:我|要求)|说好(?:的|了)|刚才不是",
        text,
    )
    if not match:
        return None
    directed = re.search(r"你|刚才不是|说好|我要的是|我明明|我刚才说|没按我", text)
    delivery = re.search(r"已(?:经|修复|修改|完成|更新|部署|提交|安装)|我(?:改|修|做|重新)|改好了|修好了", previous)
    if not directed and not delivery:
        return None
    if challenge or re.search(
        r"没让|没按|漏了|又没|说好|明明|还是没|还没|又删|改坏|错了|擅自|不符|没变|反了"
        r"|没做|怎么又|怎么还|第[三四五六七八九十3-9](?:遍|次)了", text,
    ):
        return match.group()
    return None


def review_loop(db: Path, runtime: Path, stop: threading.Event) -> None:
    """Only run the optional local worker when a write left uncached candidates."""
    script = Path(__file__).resolve().parents[2] / "tools" / "calibrate_feedback.py"
    python = runtime / "env" / "bin" / "python"
    if not python.is_file() or not script.is_file():
        return
    last = None
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        while not stop.wait(5):
            try:
                version = conn.execute("PRAGMA data_version").fetchone()[0]
                if version == last:
                    continue
                last = version
                if not conn.execute("""SELECT 1 FROM scores WHERE flags='["review_pending"]' LIMIT 1""").fetchone():
                    continue
                # Only trusted code and model paths, never paths supplied by a
                # request or read from the database. No user text in argv.
                subprocess.run(
                    [str(python), "-B", "-s", str(script), "--pending", "--db", str(db.resolve()),
                     "--model", str(runtime / "Qwen3-1.7B-Q4_K_M.gguf"),
                     "--wildfb", str(runtime / "test.jsonl"),
                     "--wildreward", str(runtime / "01.gen_action.py")],
                    cwd=script.parents[1], env={**os.environ, "PYTHONPATH": str(script.parents[1] / "src")},
                    stdout=subprocess.DEVNULL, check=True, timeout=600,
                )
            except (sqlite3.Error, OSError, subprocess.SubprocessError) as exc:
                print(f"[rage] 离线复核未完成，保留规则结果：{type(exc).__name__}", file=sys.stderr)
                last = None
                if stop.wait(60):
                    break
    finally:
        conn.close()
