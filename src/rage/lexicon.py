from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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


def _looks_like_reference_list(text: str, profanity_hits: list[str]) -> bool:
    if len(set(profanity_hits)) < 3:
        return False
    return sum(1 for marker in _REFERENCE_MARKERS if marker in text) >= 2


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

        weights: dict[str, float] = {}
        matches: dict[str, list[str]] = {}
        repeat_similarity: float | None = None

        for key, category in self.categories.items():
            hits: list[str] = []

            if key == "repeat" and prev_user_text:
                repeat_similarity = similarity(text, prev_user_text)
                if repeat_similarity >= 0.82:
                    hits.append(f"similarity:{repeat_similarity:.2f}")

            for term, pattern in category.term_patterns:
                if pattern.search(scoring_text):
                    hits.append(term)

            if key == "punctuation" and _all_caps_english(scoring_text):
                hits.append("ALL_CAPS")

            for pattern in category.patterns:
                for match in pattern.finditer(scoring_text):
                    hits.append(match.group(0))

            if hits:
                weight = category.weight
                # Similarity-only repetition is a lead, not a standalone
                # rage event; an explicit "我说了/第一遍" keeps full weight.
                if key == "repeat" and all(hit.startswith("similarity:") for hit in hits):
                    weight = 1.0
                # "你赢了" plus "我自己写" is stronger than either alone.
                if key in {"despair", "doubt"} and len(set(hits)) >= 2:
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
        return result(
            score=score,
            raw=raw,
            is_event=score >= 0.5 and not lone_mild,
            categories=weights,
            matches=matches,
            repeat_similarity=repeat_similarity,
            flags=flags,
        )
