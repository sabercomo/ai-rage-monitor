from __future__ import annotations

import json
import math
import re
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
