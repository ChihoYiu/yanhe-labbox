"""Box-scoped keyword relevance for task 4.2.

Same technique as `labbox.parsing.search` — no new dependency, no vector store:
the tokens come from that module's `tokenize` (Latin words plus CJK unigrams and
bigrams), and the score adds document frequency so that a fragment matching only
a very common character is not ranked next to one matching a rare term.

**What the number means.** `relevance` is a ranking position inside one box, on a
fixed 0-1 scale, comparable across the three source types so a single threshold
can filter all of them. It is deliberately not a probability, not a confidence,
and not a statement about whether the paper's claim is true: an uncalibrated
keyword score cannot say any of those things. The only supported reading is
"close enough to the question to quote", which is exactly what
`RetrievalConfig.min_relevance` decides.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from labbox.parsing.search import QUERY_STOPWORDS, normalize_text, tokenize

WEIGHT_COVERAGE = 0.75
WEIGHT_SATURATION = 0.20
BONUS_PHRASE = 0.10
BONUS_FIELD_NAME = 0.05
TF_SATURATION = 3.0

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Score:
    """One document against one query."""

    relevance: float
    coverage: float
    saturation: float
    matched_terms: tuple[str, ...]
    phrase_match: bool = False
    field_name_match: bool = False

    @property
    def matched_any(self) -> bool:
        return bool(self.matched_terms)


class BoxScorer:
    """One query scored against one corpus, where the corpus is one box.

    Document frequency is computed from the box's own candidates, never from the
    whole library: a term's rarity in box A must not change the ranking in box B.
    """

    def __init__(self, query: str, corpus: Iterable[str] = ()) -> None:
        self.query = (query or "").strip()
        self.query_terms: tuple[str, ...] = tuple(
            term
            for term in dict.fromkeys(tokenize(self.query))
            if term not in QUERY_STOPWORDS
        )
        self._phrase = normalize_text(_WS_RE.sub(" ", self.query)) if " " in self.query else ""
        self._total_idf = 0.0
        self._idf: dict[str, float] = {}
        self._build_idf(self.query_terms, [tokenize(text) for text in corpus])

    def _build_idf(self, terms: tuple[str, ...], documents: list[list[str]]) -> None:
        size = len(documents)
        frequencies: Counter[str] = Counter()
        for tokens in documents:
            frequencies.update(set(tokens))
        if not terms:
            return
        # Lucene-style idf keeps the value non-negative even for a term that
        # appears in every document.
        self._idf = {
            term: math.log1p((size - frequencies.get(term, 0) + 0.5) / (frequencies.get(term, 0) + 0.5))
            for term in set(terms)
        }
        self._total_idf = sum(self._idf.values())

    @property
    def usable(self) -> bool:
        return bool(self.query_terms) and self._total_idf > 0.0

    def idf(self, term: str) -> float:
        return self._idf.get(term, 0.0)

    def score(self, text: str, *, field_name_text: str = "") -> Score:
        if not self.usable or not text:
            return Score(0.0, 0.0, 0.0, ())

        counts = Counter(tokenize(text))
        matched = [term for term in self.query_terms if term in counts]
        if not matched:
            return Score(0.0, 0.0, 0.0, ())

        matched_idf = sum(self._idf[term] for term in matched)
        coverage = matched_idf / self._total_idf
        saturation = sum(
            self._idf[term] * min(counts[term], TF_SATURATION) / TF_SATURATION for term in matched
        ) / self._total_idf

        normalized = normalize_text(text)
        phrase_match = bool(self._phrase) and self._phrase in normalized
        field_name_match = False
        if field_name_text:
            field_tokens = set(tokenize(field_name_text))
            field_name_match = any(term in field_tokens for term in matched)

        relevance = WEIGHT_COVERAGE * coverage + WEIGHT_SATURATION * saturation
        if phrase_match:
            relevance += BONUS_PHRASE
        if field_name_match:
            relevance += BONUS_FIELD_NAME
        return Score(
            relevance=min(1.0, max(0.0, relevance)),
            coverage=coverage,
            saturation=saturation,
            matched_terms=tuple(matched),
            phrase_match=phrase_match,
            field_name_match=field_name_match,
        )


__all__ = ["BoxScorer", "Score"]
