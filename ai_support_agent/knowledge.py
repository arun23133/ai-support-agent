"""Knowledge-base retrieval with a from-scratch TF-IDF index.

Implemented with the standard library only (``math`` + ``collections``):
term frequency is log-scaled, inverse document frequency uses the smoothed
``ln((1+N)/(1+df)) + 1`` form, and ranking is cosine similarity.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .errors import ValidationError
from .models import Article

STOPWORDS = frozenset(
    "a an and are as at be by do for from how i in is it my of on or that the "
    "this to was we what when where why with you your".split())
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    if text is not None and not isinstance(text, str):
        raise TypeError("text must be a string")
    return [t for t in _TOKEN_RE.findall((text or "").lower())
            if t not in STOPWORDS and len(t) > 1]


@dataclass
class SearchHit:
    article: Article
    score: float

    def to_dict(self) -> dict:
        return {"article": self.article.to_dict(), "score": round(self.score, 4)}


class KnowledgeBase:
    def __init__(self, articles: list[Article] | None = None) -> None:
        self._articles: dict[str, Article] = {}
        self._idf: dict[str, float] = {}
        self._vectors: dict[str, dict[str, float]] = {}
        for article in articles or []:
            self.add(article, rebuild=False)
        self._rebuild()

    def __len__(self) -> int:
        return len(self._articles)

    def add(self, article: Article, rebuild: bool = True) -> Article:
        self._articles[article.id] = article
        if rebuild:
            self._rebuild()
        return article

    def list_articles(self) -> list[Article]:
        return sorted(self._articles.values(), key=lambda a: a.title)

    def _rebuild(self) -> None:
        docs = {aid: Counter(tokenize(a.text)) for aid, a in self._articles.items()}
        total = len(docs)
        doc_freq: Counter[str] = Counter()
        for counts in docs.values():
            doc_freq.update(counts.keys())
        self._idf = {term: math.log((1 + total) / (1 + df)) + 1.0
                     for term, df in doc_freq.items()}
        self._vectors = {aid: self._vectorise(counts) for aid, counts in docs.items()}

    def _vectorise(self, counts: Counter[str]) -> dict[str, float]:
        vector = {term: (1 + math.log(count)) * self._idf.get(term, 1.0)
                  for term, count in counts.items()}
        norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
        return {term: value / norm for term, value in vector.items()}

    def search(self, query: str, top_k: int = 3,
               category: str | None = None, min_score: float = 0.05) -> list[SearchHit]:
        if not isinstance(query, str) or not query.strip():
            raise ValidationError("search query is required")
        if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 100:
            raise ValidationError("top_k must be an integer between 1 and 100")
        if category is not None and category not in (
                "billing", "technical", "account", "shipping", "general"):
            raise ValidationError(f"unknown category: {category!r}")
        if not isinstance(min_score, (int, float)) or isinstance(min_score, bool) \
                or not 0 <= min_score <= 1:
            raise ValidationError("min_score must be between 0 and 1")
        query_vector = self._vectorise(Counter(tokenize(query)))
        if not query_vector:
            return []
        hits: list[SearchHit] = []
        for article_id, vector in self._vectors.items():
            article = self._articles[article_id]
            if category and article.category != category:
                continue
            score = sum(weight * vector.get(term, 0.0)
                        for term, weight in query_vector.items())
            if score >= min_score:
                hits.append(SearchHit(article, score))
        return sorted(hits, key=lambda h: -h.score)[:top_k]
