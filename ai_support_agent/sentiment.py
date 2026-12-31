"""Lexicon-based sentiment analysis with negation handling.

Deliberately transparent: the score is a normalised sum of matched words,
so support leads can audit exactly why a ticket was flagged as angry.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_POSITIVE = {
    "great": 2, "excellent": 2, "perfect": 2, "love": 2, "happy": 1,
    "thanks": 1, "thank": 1, "good": 1, "awesome": 2, "pleased": 1,
    "resolved": 1, "helpful": 1, "fast": 1,
}
_NEGATIVE = {
    "angry": -2, "furious": -3, "terrible": -2, "awful": -2, "hate": -2,
    "broken": -2, "frustrated": -2, "frustrating": -2, "worst": -3,
    "useless": -2, "disappointed": -1, "slow": -1, "bad": -1, "fail": -1,
    "failing": -1, "error": -1, "crash": -2, "crashing": -2, "refund": -1,
    "unacceptable": -3, "ridiculous": -2,
}
_NEGATORS = {"not", "no", "never", "isn't", "aren't", "don't", "doesn't", "can't"}
_TOKEN_RE = re.compile(r"[a-z']+")


@dataclass
class SentimentResult:
    score: float  # -1.0 .. 1.0
    label: str  # positive | neutral | negative
    matched: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"score": self.score, "label": self.label, "matched": self.matched}


def analyse_sentiment(text: str) -> SentimentResult:
    if text is not None and not isinstance(text, str):
        raise TypeError("text must be a string")
    tokens = _TOKEN_RE.findall((text or "").lower())
    total = 0
    matched: dict[str, int] = {}
    for index, token in enumerate(tokens):
        weight = _POSITIVE.get(token, _NEGATIVE.get(token, 0))
        if not weight:
            continue
        # "not good" / "never works" style negation flips polarity.
        if index > 0 and tokens[index - 1] in _NEGATORS:
            weight = -weight
        total += weight
        matched[token] = matched.get(token, 0) + weight
    # Squash into (-1, 1); ±4 raw points is already a strong signal.
    score = round(max(-1.0, min(1.0, total / 4.0)), 3)
    label = "positive" if score > 0.15 else "negative" if score < -0.15 else "neutral"
    return SentimentResult(score=score, label=label, matched=matched)
