from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from . import feedback
from .text import (
    clean_text,
    looks_like_creative_writing,
    looks_like_pasted_document,
    similarity,
)


@dataclass(slots=True)
class ScoreResult:
    score: float = 0.0
    raw: float = 0.0
    is_event: bool = False
    categories: dict[str, float] = field(default_factory=dict)
    matches: dict[str, list[str]] = field(default_factory=dict)
    repeat_similarity: float | None = None
    apology: bool = False
    defensive: bool = False
    apology_matches: list[str] = field(default_factory=list)
    defensive_matches: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    @property
    def target(self) -> str:
        for name in ("venting", "routine", "self_correction", "approval", "banter"):
            if name in self.flags:
                return name
        return "assistant" if self.is_event else "uncertain"

    @property
    def rework_level(self) -> int:
        """0 none; 1 iteration; 2 correction; 3 repeated correction."""
        if not ({"rework", "repeat"} & self.categories.keys()):
            return 0
        if not self.is_event:
            return 1
        return 3 if "repeat" in self.categories else 2

    @property
    def confidence(self) -> str:
        # Evidence strength, not a calibrated probability of a user's feelings.
        if self.target == "uncertain":
            return "low"
        if "context_repair" in self.flags or "review_repair" in self.flags:
            return "medium"
        return "high" if self.target != "assistant" or "profanity" in self.categories else "medium"


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    weight: float
    terms: tuple[str, ...]
    patterns: tuple[re.Pattern[str], ...]
    term_patterns: tuple[tuple[str, re.Pattern[str]], ...]


def _term_regex(term: str) -> re.Pattern[str]:
    if term.isascii() and any(ch.isalpha() for ch in term):
        body = r"\s+".join(re.escape(part) for part in term.split())
        return re.compile(rf"(?<![A-Za-z]){body}(?![A-Za-z])", re.IGNORECASE)
    return re.compile(re.escape(term), re.IGNORECASE)


def _all_caps_english(text: str) -> bool:
    letters = [ch for ch in text if ch.isascii() and ch.isalpha()]
    if len(letters) < 8:
        return False
    upper = sum(1 for ch in letters if ch.isupper())
    return upper / len(letters) >= 0.7


# A message that discusses the metric itself quotes several swear words as
# examples ("草、傻逼、司马、你妈的"). Those are vocabulary, not an outburst.
_REFERENCE_MARKERS = (
    "统计",
    "指标",
    "示例",
    "排行榜",
    "识别",
    "衡量",
    "概率",
    "辱骂率",
    "无语率",
    "质疑率",
    "返工率",
    "词表",
    "词库",
    "量化",
)


# Only ignore a quoted word when the following phrase explicitly discusses
# its meaning, translation, or classification. Quotation alone is not a veto.
_VOCABULARY_QUOTE = re.compile(
    r'(?:“[^“”\n]{1,32}”|「[^「」\n]{1,32}」|『[^『』\n]{1,32}』|"[^"\n]{1,32}")'
    r'(?=\s*(?:这个|那个|该)\s*词(?:语|汇)?\s*'
    r'(?:是什么意思|什么意思|怎么翻译|如何翻译|属于哪一?类|怎么分类))'
)


def _looks_like_reference_list(text: str, profanity_hits: list[str]) -> bool:
    if len(set(profanity_hits)) < 3:
        return False
    return sum(1 for marker in _REFERENCE_MARKERS if marker in text) >= 2


# Attribution veto. The scorer can tell that a message is emotionally
# negative, but not who it is aimed at. When the previous assistant turn was
# diagnosing an external problem (and not reporting work just delivered), a
# message that reports a third-party mishap is more likely venting to the
# assistant than rage at it. Preserve intensity, but do not debit the model.
_VENTING_AI_CUES = (
    "你", "您", "你说的", "你写的", "你给的", "你刚才", "你上次",
    "你搞错", "你弄错", "重写", "重新来", "再来一遍", "读题",
    "看清楚", "我说的是", "不是这个意思", "答非所问", "又错",
    "还是不对", "没听懂", "幻觉", "胡说", "编造", "自作主张",
    "解释", "回答", "说法", "结论", "判断", "建议", "方案",
    "输出", "生成", "模型",
)
_VENTING_AI_AGENCY = re.compile(
    r"给我\s*(?:写|改|生成|做|弄|搞|回答|回|部署|删|加|更新|重写|重做)"
)
_VENTING_WORK_REQUESTS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?:先|要|需要|不用|不需要|赶紧|尽快|帮我|给我|可以|能否|能不能|怎么不|为什么不|为啥不)[^，。！？]{0,4}(?:修|改|删|加|更新|部署|撤回|重做|重写)",
        r"(?:修|改|删|加|更新|部署|撤回|重做|重写)(?:一下|一遍|这个|下|掉|了|吧)",
        r"(?:这个|这里|这段|这版|这个设计|这个逻辑|右上角|界面|布局|版本号)[^，。！？]{0,8}(?:不对|没对|有问题|要|需要|改|修|删|更新|不用|不需要)",
        r"(?:这|那)(?:能|可以|要不要|需要|不用)(?:修|改|删|加|更新)",
        r"(?:设计|逻辑|界面|布局|交互)[^，。！？]{0,6}(?:不对|没对|有问题)",
        r"(?:推荐|建议)[^，。！？]{0,6}(?:不要|别|应该|用)",
        r"(?:版本号)[^，。！？]{0,6}(?:更新|改|加|呢|啊|吗|？|\?)",
        r"(?:发版|提交|合并|PR|按图|收上去|放一起|删了|撤回|撤销)",
        r"(?:增加|加|删|去掉)[^，。！？]{0,8}(?:按键|按钮|功能|字段|入口|显示|一行|这段|这块)",
    )
)
_VENTING_OTHER_AI = re.compile(
    r"(?<![A-Za-z])(?:gemini|gpt|chatgpt|claude|codex|copilot|cursor|windsurf|cline)(?![A-Za-z])"
    r"[^，。！？]{0,12}(?:给我|把我|改|写|生成|弄|搞|删|加|部署|回答|说)",
    re.IGNORECASE,
)
_VENTING_WORK_REPORT = (
    "已部署", "部署到", "已合并", "已发布", "已修复", "修复已写好",
    "改好了", "已写好", "已重启", "服务已重启", "已提交", "已更新到",
    "合并到", "PR #", "发版",
)
_VENTING_THIRD_PARTY = (
    "mac", "windows", "win", "magpie", "workbuddy", "系统", "软件",
    "账号", "同步", "功能", "版本", "更新", "服务器", "网络", "电脑",
    "手机", "app", "插件", "数据库", "登录", "退出",
)
_VENTING_NARRATIVE = (
    "明明", "昨晚", "刚才", "已经", "本来", "结果", "给我", "把我",
    "那边", "这边", "它", "又",
)
_VENTING_EXTERNAL_EVENT = re.compile(
    r"(?:我|我的|这边|那边|它|(?<![A-Za-z])(?:mac|win|windows)(?![A-Za-z])|"
    r"系统|账号|同步|功能|版本|网络|电脑|手机|服务器|软件|插件)"
    r"[^。！？]{0,15}(?:明明|刚|昨晚|刚才|已经|被|给我|把我|没了|过期|"
    r"反向|失败|崩了|挂了)",
    re.IGNORECASE,
)


def _vent_cue(text: str, cue: str) -> bool:
    """Match ASCII product names on word boundaries, Chinese by substring."""
    if cue.isascii() and any(ch.isalpha() for ch in cue):
        return bool(
            re.search(rf"(?<![A-Za-z]){re.escape(cue)}(?![A-Za-z])", text, re.IGNORECASE)
        )
    return cue in text


def _has_ai_directed_cue(text: str) -> bool:
    if any(_vent_cue(text, cue) for cue in _VENTING_AI_CUES):
        return True
    if _VENTING_AI_AGENCY.search(text):
        return True
    return any(pattern.search(text) for pattern in _VENTING_WORK_REQUESTS)


def _quotes_previous(text: str, prev: str | None) -> bool:
    if not prev or len(text) < 12 or len(text) > 1500:
        return False
    window = prev[:4000]
    match = SequenceMatcher(None, text, window, autojunk=False).find_longest_match(
        0, len(text), 0, len(window)
    )
    return match.size >= 10


def _looks_like_third_party_venting(text: str, prev: str | None) -> bool:
    """A conservative, read-only guess that the user is venting about a third
    party rather than at the assistant. It deliberately errs on the side of
    returning False; callers must treat it as a review hint, not a verdict.
    """
    if not text or _has_ai_directed_cue(text) or _VENTING_OTHER_AI.search(text):
        return False
    if _quotes_previous(text, prev):
        return False
    if prev and any(cue in prev for cue in _VENTING_WORK_REPORT):
        return False
    if not _VENTING_EXTERNAL_EVENT.search(text):
        return False
    third = [cue for cue in _VENTING_THIRD_PARTY if _vent_cue(text, cue)]
    if not third:
        return False
    narrative = [cue for cue in _VENTING_NARRATIVE if cue in text]
    overlap = [cue for cue in third if prev and _vent_cue(prev, cue)]
    return bool(overlap) or len(third) >= 2 or (len(third) >= 1 and len(narrative) >= 2)


USER_LEXICON_VERSION = 1


def _empty_user_lexicon() -> dict[str, Any]:
    return {"version": USER_LEXICON_VERSION, "terms": {}, "patterns": {}, "safe_patterns": []}


def _validate_user_lexicon(data: dict[str, Any], categories: set[str] | tuple[str, ...]) -> None:
    if not isinstance(data, dict):
        raise ValueError("用户词库必须是 JSON 对象")
    for section_name in ("terms", "patterns"):
        section = data.get(section_name, {})
        if section is None:
            continue
        if not isinstance(section, dict):
            raise ValueError(f"{section_name} 必须是对象")
        for key, values in section.items():
            if key not in categories:
                raise ValueError(f"未知类别：{key}")
            if not isinstance(values, list):
                raise ValueError(f"{section_name}.{key} 必须是数组")
            for value in values:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{section_name}.{key} 里有空词条")
                if section_name == "patterns":
                    try:
                        re.compile(value, re.IGNORECASE)
                    except re.error as exc:
                        raise ValueError(f"正则无效：{value}（{exc}）") from exc
    safe = data.get("safe_patterns", [])
    if safe is None:
        return
    if not isinstance(safe, list):
        raise ValueError("safe_patterns 必须是数组")
    for value in safe:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("safe_patterns 里有空条目")
        try:
            re.compile(value, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"排除正则无效：{value}（{exc}）") from exc


def load_user_lexicon(
    path: str | Path,
    categories: set[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    path = Path(path).expanduser()
    if not path.exists():
        return _empty_user_lexicon()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败：{exc}") from exc
    if categories is None:
        categories = tuple(Lexicon.load().categories)
    _validate_user_lexicon(data, categories)
    return data


def save_user_lexicon(
    path: str | Path,
    data: dict[str, Any],
    categories: set[str] | tuple[str, ...] | None = None,
) -> None:
    path = Path(path).expanduser()
    if categories is None:
        categories = tuple(Lexicon.load().categories)
    _validate_user_lexicon(data, categories)
    data = copy.deepcopy(data)
    data.setdefault("version", USER_LEXICON_VERSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(temp, 0o600)
    os.replace(temp, path)


def merge_user_lexicon(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    categories = set(merged.get("categories", {}))
    _validate_user_lexicon(overlay, categories)
    for section_name in ("terms", "patterns"):
        for key, values in overlay.get(section_name, {}).items():
            target = merged["categories"][key].setdefault(section_name, [])
            for value in values:
                if value not in target:
                    target.append(value)
    safe = merged.setdefault("safe_patterns", [])
    for value in overlay.get("safe_patterns", []):
        if value not in safe:
            safe.append(value)
    digest = hashlib.sha1(
        json.dumps(overlay, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()[:8]
    merged["version"] = f"{base.get('version', 'unknown')}+user-{digest}"
    return merged


def add_user_terms(
    path: str | Path,
    terms: list[str] | tuple[str, ...],
    category: str = "profanity",
    *,
    regex: bool = False,
) -> dict[str, Any]:
    path = Path(path).expanduser()
    base = Lexicon.load()
    if category not in base.categories:
        raise ValueError(f"未知类别：{category}")
    data = load_user_lexicon(path, base.categories)
    section = "patterns" if regex else "terms"
    target = data.setdefault(section, {}).setdefault(category, [])
    builtin = base.raw.get("categories", {}).get(category, {}).get(section, [])
    added: list[str] = []
    skipped: list[dict[str, str]] = []
    for item in terms:
        term = str(item).strip()
        if not term:
            continue
        if regex:
            try:
                re.compile(term, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"正则无效：{term}（{exc}）") from exc
        if term in builtin:
            skipped.append({"term": term, "reason": "已在内置词库"})
            continue
        if term in target:
            skipped.append({"term": term, "reason": "已在自定义词库"})
            continue
        target.append(term)
        added.append(term)
    if added:
        save_user_lexicon(path, data, base.categories)
    return {
        "path": str(path),
        "category": category,
        "regex": regex,
        "added": added,
        "skipped": skipped,
    }


def remove_user_terms(
    path: str | Path,
    terms: list[str] | tuple[str, ...],
    category: str = "profanity",
    *,
    regex: bool = False,
) -> dict[str, Any]:
    path = Path(path).expanduser()
    base = Lexicon.load()
    if category not in base.categories:
        raise ValueError(f"未知类别：{category}")
    data = load_user_lexicon(path, base.categories)
    section = "patterns" if regex else "terms"
    target = data.setdefault(section, {}).setdefault(category, [])
    builtin = base.raw.get("categories", {}).get(category, {}).get(section, [])
    removed: list[str] = []
    skipped: list[dict[str, str]] = []
    for item in terms:
        term = str(item).strip()
        if not term:
            continue
        if term in builtin:
            skipped.append({"term": term, "reason": "内置词条不能删除"})
            continue
        if term not in target:
            skipped.append({"term": term, "reason": "不在自定义词库"})
            continue
        target.remove(term)
        removed.append(term)
    if removed:
        if _has_custom_entries(data):
            save_user_lexicon(path, data, base.categories)
        else:
            path.unlink(missing_ok=True)
    return {
        "path": str(path),
        "category": category,
        "regex": regex,
        "removed": removed,
        "skipped": skipped,
    }


def user_lexicon_summary(path: str | Path) -> dict[str, Any]:
    path = Path(path).expanduser()
    exists = path.exists()
    data = load_user_lexicon(path) if exists else _empty_user_lexicon()
    return {
        "path": str(path),
        "exists": exists,
        "version": data.get("version", USER_LEXICON_VERSION),
        "terms": data.get("terms", {}),
        "patterns": data.get("patterns", {}),
        "safe_patterns": data.get("safe_patterns", []),
    }


def _has_custom_entries(overlay: dict[str, Any]) -> bool:
    return any(
        bool(overlay.get(section, {}).get(key))
        for section in ("terms", "patterns")
        for key in overlay.get(section, {})
    ) or bool(overlay.get("safe_patterns"))


def effective_lexicon_payload(path: str | Path | None = None) -> dict[str, Any]:
    """Return the built-in lexicon merged with the user overlay."""
    base = Lexicon.load()
    if path is None:
        from .store import default_lexicon_path

        path = default_lexicon_path()
    path = Path(path).expanduser()
    if not path.exists():
        return {
            "source": "default",
            "version": base.version,
            "lexicon": copy.deepcopy(base.raw),
        }
    overlay = load_user_lexicon(path, base.categories)
    if not _has_custom_entries(overlay):
        return {
            "source": "default",
            "version": base.version,
            "lexicon": copy.deepcopy(base.raw),
        }
    merged = merge_user_lexicon(base.raw, overlay)
    return {
        "source": "custom",
        "version": merged["version"],
        "custom_terms": overlay.get("terms", {}),
        "lexicon": copy.deepcopy(merged),
    }


def _overlay_from_effective(base: Lexicon, effective: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(effective, dict):
        raise ValueError("lexicon 必须是 JSON 对象")
    overlay = _empty_user_lexicon()
    base_categories = base.raw.get("categories", {})

    if "categories" in effective:
        categories = effective["categories"]
        if not isinstance(categories, dict):
            raise ValueError("lexicon.categories 必须是对象")
        for key, spec in categories.items():
            if key not in base_categories:
                raise ValueError(f"未知类别：{key}")
            if not isinstance(spec, dict):
                raise ValueError(f"categories.{key} 必须是对象")
            for section in ("terms", "patterns"):
                values = spec.get(section, [])
                if values is None:
                    values = []
                if not isinstance(values, list):
                    raise ValueError(f"categories.{key}.{section} 必须是数组")
                builtin = base_categories[key].get(section, [])
                for value in values:
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(f"categories.{key}.{section} 里有空词条")
                    if value not in builtin:
                        overlay[section].setdefault(key, []).append(value)
        safe = effective.get("safe_patterns", [])
        if safe is None:
            safe = []
        if not isinstance(safe, list):
            raise ValueError("lexicon.safe_patterns 必须是数组")
        builtin_safe = base.raw.get("safe_patterns", [])
        overlay["safe_patterns"] = [
            value
            for value in safe
            if isinstance(value, str) and value.strip() and value not in builtin_safe
        ]
    else:
        overlay["terms"] = effective.get("terms", {})
        overlay["patterns"] = effective.get("patterns", {})
        overlay["safe_patterns"] = effective.get("safe_patterns", [])
    _validate_user_lexicon(overlay, base.categories)
    return overlay


def save_effective_lexicon(path: str | Path, effective: dict[str, Any]) -> dict[str, Any]:
    """Store only the user delta from a full effective lexicon payload."""
    path = Path(path).expanduser()
    base = Lexicon.load()
    overlay = _overlay_from_effective(base, effective)
    if _has_custom_entries(overlay):
        save_user_lexicon(path, overlay, base.categories)
    else:
        path.unlink(missing_ok=True)
    return effective_lexicon_payload(path)


def reset_user_lexicon(path: str | Path | None = None) -> dict[str, Any]:
    if path is None:
        from .store import default_lexicon_path

        path = default_lexicon_path()
    Path(path).expanduser().unlink(missing_ok=True)
    return effective_lexicon_payload(path)


class Lexicon:
    def __init__(self, data: dict[str, Any]):
        self.version = str(data.get("version", "unknown"))
        self.raw = data
        self.reviewer: feedback.Reviewer | None = None
        self.categories: dict[str, Category] = {}
        for key, spec in data.get("categories", {}).items():
            patterns = tuple(re.compile(p, re.IGNORECASE) for p in spec.get("patterns", []))
            terms = tuple(spec.get("terms", []))
            term_patterns = tuple((term, _term_regex(term)) for term in terms)
            self.categories[key] = Category(
                key=key,
                label=spec.get("label", key),
                weight=float(spec.get("weight", 1)),
                terms=terms,
                patterns=patterns,
                term_patterns=term_patterns,
            )
        self.safe_patterns = tuple(
            re.compile(pattern, re.IGNORECASE) for pattern in data.get("safe_patterns", [])
        )
        assistant = data.get("assistant", {})
        self.apology_terms = tuple(assistant.get("apology_terms", []))
        self.defensive_terms = tuple(assistant.get("defensive_terms", []))

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Lexicon":
        if path is None:
            path = Path(__file__).resolve().parent / "data" / "lexicon_zh.json"
        with Path(path).open("r", encoding="utf-8") as handle:
            return cls(json.load(handle))

    @classmethod
    def load_default(cls, user_path: str | Path | None = None) -> "Lexicon":
        """Load the built-in lexicon plus the user's local overlay, if any."""
        base = cls.load()
        if user_path is None:
            from .store import default_lexicon_path

            user_path = default_lexicon_path()
        path = Path(user_path).expanduser()
        if not path.exists():
            return base
        try:
            overlay = load_user_lexicon(path, base.categories)
            return cls(merge_user_lexicon(base.raw, overlay))
        except (OSError, ValueError, json.JSONDecodeError, re.error) as exc:
            print(f"[warn] 用户词库读取失败，已忽略：{path} · {exc}", file=sys.stderr)
            return base

    @property
    def labels(self) -> dict[str, str]:
        return {key: category.label for key, category in self.categories.items()}

    def assistant_signals(self, text: str | None) -> tuple[bool, bool, list[str], list[str]]:
        if not text:
            return False, False, [], []
        normalized = re.sub(r"\s+", " ", text.lower())
        apology_matches = sorted({term for term in self.apology_terms if term.lower() in normalized})
        defensive_matches = sorted(
            {term for term in self.defensive_terms if term.lower() in normalized}
        )
        return bool(apology_matches), bool(defensive_matches), apology_matches, defensive_matches

    def score(
        self,
        text: str,
        *,
        prev_user_text: str | None = None,
        prev_assistant_text: str | None = None,
    ) -> ScoreResult:
        cleaned = clean_text(text)
        if not cleaned:
            return ScoreResult()

        apology, defensive, apology_matches, defensive_matches = self.assistant_signals(
            prev_assistant_text
        )

        def result(**kwargs: Any) -> ScoreResult:
            return ScoreResult(
                apology=apology,
                defensive=defensive,
                apology_matches=apology_matches,
                defensive_matches=defensive_matches,
                **kwargs,
            )

        # Fiction prompts describe characters who swear, despair and beg for
        # rewrites; none of it is aimed at the model.
        if looks_like_creative_writing(cleaned):
            return result(flags=["creative_writing"])

        # Long pasted documents are the main source of false positives. Keep
        # the opening and closing remarks; the middle is usually a document,
        # a transcript, or a code dump, not the emotional turn. For long
        # messages only explicit profanity is trusted; a novel's "麻了" or a
        # pasted Q&A's "重写" is not the user being angry at the model.
        pasted = looks_like_pasted_document(text) or looks_like_pasted_document(cleaned)
        is_long = len(cleaned) > 1200 or pasted
        scoring_text = cleaned
        if is_long:
            scoring_text = cleaned[:250] + " " + cleaned[-350:]

        # Remove known harmless compounds before matching.
        for pattern in self.safe_patterns:
            scoring_text = pattern.sub(" ", scoring_text)

        # Suppress only profanity in the quoted span; leave other complaint
        # signals and independent profanity in the same turn untouched.
        profanity_text = _VOCABULARY_QUOTE.sub(lambda m: " " * len(m[0]), scoring_text)

        weights: dict[str, float] = {}
        matches: dict[str, list[str]] = {}
        repeat_similarity: float | None = None

        for key, category in self.categories.items():
            hits: list[str] = []
            matching_text = profanity_text if key == "profanity" else scoring_text

            if key == "repeat" and prev_user_text:
                repeat_similarity = similarity(text, prev_user_text)
                if repeat_similarity >= 0.82:
                    hits.append(f"similarity:{repeat_similarity:.2f}")

            for term, pattern in category.term_patterns:
                # Do not disable unrelated custom terms in the same sentence.
                if key == "rework" and term == "不对":
                    if re.search(r"(?<!对)(?<!有没有)(?<!是否有)不对", scoring_text):
                        hits.append(term)
                elif pattern.search(matching_text):
                    hits.append(term)

            if key == "punctuation" and _all_caps_english(scoring_text):
                hits.append("ALL_CAPS")

            for pattern in category.patterns:
                for match in pattern.finditer(matching_text):
                    # The built-in doubt and volume patterns overlap on question runs.
                    hit = match.group(0)
                    if key == "punctuation" and re.fullmatch(r"[?？]{4,}", hit):
                        doubt = self.categories.get("doubt")
                        if doubt and any(p.fullmatch(hit) for p in doubt.patterns):
                            continue
                    hits.append(hit)

            if hits:
                weight = category.weight
                # Similarity-only repetition is a lead, not a standalone
                # rage event; an explicit "我说了/第一遍" keeps full weight.
                if key == "repeat" and all(hit.startswith("similarity:") for hit in hits):
                    weight = 1.0
                # "你赢了" plus "我自己写" is stronger than either alone.
                distinct = {"???" if re.fullmatch(r"[?？]{3,}", h) else h for h in hits}
                if key in {"despair", "doubt"} and len(distinct) >= 2:
                    weight += 1.0
                # A pile of exclamation marks ("！！！！") is shouting even
                # without any other word; a plain "！！" is just emphasis.
                if key == "punctuation":
                    longest_bang = max(
                        (
                            len(hit)
                            for hit in hits
                            if hit and all(ch in "!！" for ch in hit)
                        ),
                        default=0,
                    )
                    if longest_bang >= 4:
                        weight += 1.0
                weights[key] = weight
                matches[key] = sorted(set(hits))[:8]

        flags: list[str] = []
        if _looks_like_reference_list(scoring_text, matches.get("profanity", [])):
            return result(flags=["quoted_profanity"])

        if is_long:
            weights = {key: value for key, value in weights.items() if key == "profanity"}
            matches = {key: value for key, value in matches.items() if key in weights}

        elif weights and _looks_like_third_party_venting(cleaned, prev_assistant_text):
            flags.append("venting")
        else:
            # The model only gets a vote on ambiguous turns with independent
            # repair evidence. Explicit blame and non-AI uses take priority.
            evidence = feedback.violation(scoring_text)
            neutral = feedback.non_complaint(scoring_text, matches) if matches else None
            if neutral and not evidence:
                flags.append(neutral)
            elif "rework" in self.categories and "rework" not in weights:
                if evidence:
                    flags.append("context_repair")
                elif self.reviewer and "profanity" not in weights:
                    challenge = "doubt" in weights or "despair" in weights
                    cue = feedback.repair_evidence(scoring_text, prev_assistant_text, challenge)
                    if cue:
                        vote = self.reviewer(feedback.context(prev_user_text, prev_assistant_text, text))
                        if vote is None:
                            flags.append("review_pending")
                        elif vote:
                            flags.append("review_repair")
                            evidence = cue
                if evidence:
                    weights["rework"] = self.categories["rework"].weight
                    matches["rework"] = [evidence]

        raw = sum(weights.values())
        score = 1.0 - math.exp(-raw / 2.5) if raw > 0 else 0.0
        # A single similarity match is a lead, not a standalone event.
        if weights.get("repeat") == 1.0 and len(weights) == 1:
            score = 0.0
        # A lone "算了" or "？？？" (weight 2) is mild, not a rage event.
        lone_mild = (
            len(weights) == 1
            and raw <= 2
            and next(iter(weights), "") in {"despair", "doubt"}
        )
        if any(flag in {"routine", "self_correction", "approval", "banter"} for flag in flags):
            score = 0.0
        return result(
            score=score,
            raw=raw,
            is_event=score >= 0.5 and not lone_mild and "venting" not in flags,
            categories=weights,
            matches=matches,
            repeat_similarity=repeat_similarity,
            flags=flags,
        )
