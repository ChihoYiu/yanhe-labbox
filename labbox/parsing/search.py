"""Keyword retrieval over parsed evidence spans.

Plain inverted-free term matching, no vector store and no LLM: it has to be good
enough to prove that a hit can walk back to `paper_id` + page/paragraph.
Every query is scoped to one `box_id`.

`rank_texts` and `locator_for` are public because the box-scoped index
(`labbox.boxscope`) ranks the same way over its own records: keyword, hybrid and
any later rerank step must share one scoring rule so that results stay comparable
across the retrieval paths.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable

from .models import EvidenceSpan, Paper
from .store import PaperStore

_LATIN_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._%+\-/]*")
_CJK_RUN_RE = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]+")
_SNIPPET_RADIUS = 110
# The page value an unranked-last candidate sorts with; pages are 1-based.
_NO_PAGE = 10**9

# Question words carry no topical weight. Keeping them in a query's denominator
# made a short definitional query like "MACM是什么" score near zero even when the
# paper contains the acronym verbatim; retrieval and the QA coverage gate share
# this list so they cannot disagree about what the question is about.
QUERY_STOPWORDS = frozenset(
    """
    a an the and or but if then than that this these those of for with without in on
    at to from by as is are was were be been being it its they them their which what
    when where how all any both each more most other some such no nor not only own
    same so too very can will just should now also into over under about before
    between during using used use
    what's whats define definition meaning means stand stands abbreviation acronym
    的 了 和 与 及 或 在 是 有 为 对 从 到 中 上 下 该 其 此 而 并 都 已 被 把 通过
    进行 以及 可以 大约 其中 相同 不同 分别 主要 本文 论文 文章 文献 结果 显示 表明 认为 由于 因此
    什么 什 么 是什 什么是 定义 含义 意思 缩写 全称 介绍 解释 说明 请问 一下
    怎么 如何 多少 多 少 哪 哪些 哪个 为何 为什么
    """.split()
)


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def tokenize(text: str) -> list[str]:
    """Latin words plus CJK unigrams and bigrams (no analyser dependency)."""

    norm = normalize_text(text)
    tokens = [match.group(0).strip(".,:;()[]\"'") for match in _LATIN_TOKEN_RE.finditer(norm)]
    for run in _CJK_RUN_RE.findall(norm):
        if len(run) == 1:
            tokens.append(run)
            continue
        tokens.extend(run)
        tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    return [token for token in tokens if token]


def rank_texts(
    items: Iterable[Any], query: str
) -> list[tuple[Any, float, list[str], str]]:
    """Score candidates exposing `.text` / `.section` / `.page_start` / `.paragraph_index`.

    Ranking happens before any box logic on purpose: callers hand in a set that is
    already scoped to one box (see `BoxIndex.records`), so the scorer never sees
    another box's documents and cannot rank them highly.

    Returns ``(item, score, matched_terms, snippet)`` ordered best-first.
    """

    query = (query or "").strip()
    if not query:
        return []
    query_tokens = tokenize(query)
    if not query_tokens:
        return []
    wanted = set(query_tokens)
    phrase = normalize_text(re.sub(r"\s+", " ", query)).strip()
    multiword = len(query.split()) > 1

    scored: list[tuple[Any, float, list[str], str]] = []
    for item in items:
        text = getattr(item, "text", "") or ""
        text_norm = normalize_text(text)
        matched = {token for token in wanted if token in text_norm}
        if not matched:
            continue
        coverage = len(matched) / len(wanted)
        occurrences = sum(text_norm.count(token) for token in matched)
        score = coverage * 100 + min(occurrences, 20) * 2
        if multiword and phrase in text_norm:
            score += 60
        section = getattr(item, "section", None)
        if section and normalize_text(section) in wanted:
            score += 10
        scored.append(
            (
                item,
                score,
                sorted(matched, key=lambda token: query.lower().find(token)),
                _snippet(text, matched, phrase),
            )
        )

    scored.sort(
        key=lambda entry: (
            -entry[1],
            getattr(entry[0], "page_start", None) or _NO_PAGE,
            getattr(entry[0], "paragraph_index", None) or 0,
        )
    )
    return scored


def locator_for(
    page_start: int | None,
    page_end: int | None,
    paragraph_index: int | None,
    *,
    kind: str = "",
) -> str:
    """Human-readable position, preferring a page and falling back to a paragraph."""

    prefix = f"{kind} " if kind and kind != "论文" else ""
    if page_start is not None:
        if page_end not in (None, page_start):
            return f"{prefix}第 {page_start}-{page_end} 页"
        return f"{prefix}第 {page_start} 页"
    if paragraph_index is not None:
        return f"{prefix}段落 {paragraph_index}"
    return "位置未知"


@dataclass
class SearchHit:
    evidence_id: str
    paper_id: str
    box_id: str
    paper_title: str | None
    section: str | None
    page_start: int | None
    page_end: int | None
    paragraph_index: int | None
    text: str
    snippet: str
    score: float
    matched_terms: list[str] = field(default_factory=list)

    @property
    def locator(self) -> str:
        return locator_for(self.page_start, self.page_end, self.paragraph_index)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "paper_id": self.paper_id,
            "box_id": self.box_id,
            "paper_title": self.paper_title,
            "section": self.section,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "paragraph_index": self.paragraph_index,
            "locator": self.locator,
            "snippet": self.snippet,
            "text": self.text,
            "score": round(self.score, 3),
            "matched_terms": list(self.matched_terms),
        }


def search_box(
    store: PaperStore,
    *,
    box_id: str,
    query: str,
    paper_id: str | None = None,
    limit: int = 10,
) -> list[SearchHit]:
    """Rank evidence spans in one box against `query`.

    The candidate set comes from `store.spans(box_id)`, which reads one box bucket
    only; other boxes are never consulted, per the isolation rule. A missing box
    scope fails closed instead of searching everything.
    """

    cleaned = (box_id or "").strip() if isinstance(box_id, str) else ""
    if not cleaned:
        from labbox.boxscope.errors import box_context_error  # local: parsing loads first

        raise box_context_error(box_id)

    ranked = rank_texts(store.spans(cleaned, paper_id=paper_id), query)
    hits = [
        SearchHit(
            evidence_id=span.id,
            paper_id=span.paper_id,
            box_id=span.box_id,
            paper_title=_title_of(store, span),
            section=span.section,
            page_start=span.page_start,
            page_end=span.page_end,
            paragraph_index=span.paragraph_index,
            text=span.text,
            snippet=snippet,
            score=score,
            matched_terms=matched,
        )
        for span, score, matched, snippet in ranked
    ]
    return hits[:limit] if limit > 0 else []


def _title_of(store: PaperStore, span: EvidenceSpan) -> str | None:
    paper: Paper | None = store.paper_of(span.paper_id)
    return paper.title if paper else None


def _snippet(text_norm_source: str, matched: set[str], phrase: str) -> str:
    position = -1
    if phrase and " " in phrase:
        position = normalize_text(text_norm_source).find(phrase)
    if position < 0:
        for token in sorted(matched, key=len, reverse=True):
            position = normalize_text(text_norm_source).find(token)
            if position >= 0:
                break
    if position < 0:
        position = 0
    start = max(0, position - _SNIPPET_RADIUS)
    end = min(len(text_norm_source), position + _SNIPPET_RADIUS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text_norm_source) else ""
    return f"{prefix}{text_norm_source[start:end].strip()}{suffix}"
