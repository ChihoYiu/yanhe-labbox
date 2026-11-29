"""The citation gate: nothing reaches the user without an in-box source (task 4.5).

Two jobs, kept together because they are the same check seen from either side:

* build a :class:`labbox.qa.models.Citation` out of an ``EvidenceSpan``, quoting the
  span verbatim, for any handler that produces structured output rather than a QA
  answer;
* re-validate every citation, paper, dataset and experiment id a handler produced
  against the request's :class:`~labbox.boxscope.context.BoxContext` before the result
  is returned, dropping what is not in this box and saying so in ``warnings``.

Both halves come from task 4.3 rather than from new code here. Quotes are checked with
:func:`labbox.qa.verify.verbatim_quote` — which hands back the *source's own*
characters, so a summary that rewraps or re-punctuates a sentence still cites it, and
one that rewords it does not — and box membership is resolved through
:class:`labbox.qa.sources.PaperSpanResolver`, the same read path that already refuses
another box's id. ``AnswerClaim`` and ``DroppedItem`` are theirs too, so a routed task
and a plain question produce one auditable shape, not two.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.boxscope.context import BoxContext
from labbox.parsing.models import EvidenceSpan, Paper
from labbox.parsing.store import PaperStore
from labbox.qa.errors import (
    CITATION_EVIDENCE_UNKNOWN,
    CITATION_QUOTE_NOT_IN_SOURCE,
    CLAIM_NOT_GROUNDED,
    drop_reason_message,
)
from labbox.qa.models import (
    KIND_COMPUTED_RESULT,
    SOURCE_PAPER_SPAN,
    AnswerClaim,
    Citation,
    DroppedItem,
    SourceRef,
    VerificationReport,
)
from labbox.qa.sources import PaperSpanResolver, ResolvedSource
from labbox.qa.verify import verbatim_quote

from .errors import TASK_DATASET_NOT_IN_BOX, TASK_PAPER_NOT_IN_BOX, TaskError


@dataclass
class EvidenceBroker:
    """Citation factory and box-scope auditor for one task run."""

    context: BoxContext
    papers: PaperStore
    datasets: Any = None
    dropped_citations: list[DroppedItem] = field(default_factory=list)
    dropped_claims: list[DroppedItem] = field(default_factory=list)
    _resolver: PaperSpanResolver = field(init=False)
    _citations: dict[tuple[str, str], Citation] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._resolver = PaperSpanResolver(self.papers)

    # --- reads: always inside this box ------------------------------------

    def resolve(self, evidence_id: str) -> ResolvedSource | None:
        """The span this box actually holds, with its locator and label.

        The resolver is task 4.3's: another box's id and a nonexistent id answer
        identically, so a citation attempt cannot confirm what another box holds.
        """

        return self._resolver.resolve(evidence_id, box_id=self.context.box_id)

    def span(self, evidence_id: str) -> EvidenceSpan | None:
        return self.papers.span_in_box(evidence_id, self.context.box_id)

    def spans_of_paper(self, paper_id: str) -> list[EvidenceSpan]:
        return self.papers.spans(self.context.box_id, paper_id=paper_id)

    def paper(self, paper_id: str) -> Paper | None:
        return self.papers.paper_in_box(paper_id, self.context.box_id)

    def require_paper(self, paper_id: str) -> Paper:
        paper = self.paper(paper_id)
        if paper is None:
            raise TaskError(
                TASK_PAPER_NOT_IN_BOX,
                details={"paper_id": paper_id, "box_id": self.context.box_id},
            )
        return paper

    def require_dataset(self, dataset_id: str) -> Any:
        """Dataset scope check, duck-typed so ``DatasetStore`` stays task-local."""

        found = self.datasets.get(dataset_id, self.context.box_id) if self.datasets else None
        if found is None:
            raise TaskError(
                TASK_DATASET_NOT_IN_BOX,
                details={"dataset_id": dataset_id, "box_id": self.context.box_id},
            )
        return found

    # --- citations --------------------------------------------------------

    def cite_span(
        self,
        span: EvidenceSpan,
        *,
        quote: str | None = None,
        relevance: float | None = None,
    ) -> int | None:
        """Cite a span of this box; return the 1-based position of that citation.

        The position is what an `AnswerClaim.citation_indexes` entry needs, and it is
        handed out here rather than counted by the caller, so a statement can only
        point at a citation this gate already accepted.
        """

        resolved = self.resolve(span.id)
        if resolved is None:
            self._drop_citation(span.id, CITATION_EVIDENCE_UNKNOWN)
            return None
        text = resolved.text
        if quote is not None:
            verbatim = verbatim_quote(text, quote)
            if verbatim is None:
                self._drop_citation(span.id, CITATION_QUOTE_NOT_IN_SOURCE)
                return None
            text = verbatim
        citation = Citation(
            evidence_id=span.id,
            paper_id=resolved.paper_id,
            quote=text,
            page_start=resolved.page_start,
            relevance=relevance,
            source_ref=SourceRef(
                source_type=SOURCE_PAPER_SPAN,
                source_id=span.id,
                box_id=resolved.box_id,
                label=resolved.label,
                locator=resolved.locator,
                url=resolved.url,
            ),
            section=resolved.section,
            paragraph_index=resolved.paragraph_index,
        )
        return self._store(citation)

    def cite_evidence(
        self,
        evidence_id: str,
        *,
        quote: str | None = None,
        relevance: float | None = None,
    ) -> int | None:
        span = self.span(evidence_id)
        if span is None:
            self._drop_citation(evidence_id, CITATION_EVIDENCE_UNKNOWN)
            return None
        return self.cite_span(span, quote=quote, relevance=relevance)

    def cite_resolved(
        self,
        resolved: ResolvedSource,
        *,
        quote: str | None = None,
        relevance: float | None = None,
    ) -> int | None:
        """Cite a source that came out of task 4.3's resolver or task 4.2's retrieval.

        Only the resolver's own text is compared against, and the citation keeps the
        locator it was read with, so a chip in the UI lands on the right paragraph.
        """

        if resolved.box_id != self.context.box_id:
            self._drop_citation(resolved.source_id, CITATION_EVIDENCE_UNKNOWN)
            return None
        text = resolved.text
        if quote is not None:
            verbatim = verbatim_quote(text, quote)
            if verbatim is None:
                self._drop_citation(resolved.source_id, CITATION_QUOTE_NOT_IN_SOURCE)
                return None
            text = verbatim
        citation = Citation(
            evidence_id=resolved.source_id,
            paper_id=resolved.paper_id,
            quote=text,
            page_start=resolved.page_start,
            relevance=relevance,
            source_ref=SourceRef(
                source_type=resolved.source_type,
                source_id=resolved.source_id,
                box_id=resolved.box_id,
                label=resolved.label,
                locator=resolved.locator,
                url=resolved.url,
            ),
            section=resolved.section,
            paragraph_index=resolved.paragraph_index,
        )
        return self._store(citation)

    def _store(self, citation: Citation) -> int:
        key = (citation.evidence_id, citation.quote)
        existing = self._citations.get(key)
        if existing is None:
            self._citations[key] = citation
        elif citation.relevance and not existing.relevance:
            existing.relevance = citation.relevance
        return list(self._citations).index(key) + 1

    def citations(self) -> list[Citation]:
        return list(self._citations.values())

    def collect(self, citations: Iterable[Citation]) -> list[Citation]:
        for citation in citations:
            self._citations.setdefault((citation.evidence_id, citation.quote), citation)
        return self.citations()

    # --- grounding --------------------------------------------------------

    def keep_grounded(self, claims: Iterable[AnswerClaim]) -> list[AnswerClaim]:
        """Drop claims this box's text does not support, and say why for each.

        `computed_result` is the one kind exempted: a statistic is checked against the
        dataset that produced it, not against a sentence, and forcing it to look like a
        quotation would be the same invention under a different name. Everything else
        has to appear verbatim in one of the spans it cites — which is what makes the
        extractive answers in this package safe to read without a model in the loop.
        """

        kept: list[AnswerClaim] = []
        for claim in claims:
            if claim.kind == KIND_COMPUTED_RESULT:
                kept.append(claim)
                continue
            if not claim.evidence_ids:
                self._drop_claim(claim, CLAIM_NOT_GROUNDED, evidence_id=None)
                continue
            sources = [self.resolve(evidence_id) for evidence_id in claim.evidence_ids]
            usable = [item for item in sources if item is not None]
            if not usable:
                self._drop_claim(
                    claim, CITATION_EVIDENCE_UNKNOWN, evidence_id=claim.evidence_ids[0]
                )
                continue
            if not any(verbatim_quote(item.text, claim.text) for item in usable):
                self._drop_claim(
                    claim,
                    CLAIM_NOT_GROUNDED,
                    evidence_id=",".join(claim.evidence_ids)[:80],
                )
                continue
            kept.append(claim)
        return kept

    # --- audit ------------------------------------------------------------

    def verification(self) -> VerificationReport:
        """Task 4.3's audit shape, so one report reads the same from either layer."""

        return VerificationReport(
            retrieved_sources=len(self._citations) + len(self.dropped_citations),
            usable_sources=len(self._citations),
            claims_proposed=len(self.dropped_claims),
            citations_dropped=list(self.dropped_citations),
            claims_rejected=list(self.dropped_claims),
        )

    @property
    def warnings(self) -> list[str]:
        return [item.message for item in self.dropped_citations + self.dropped_claims]

    def _drop_citation(self, evidence_id: str, reason: str) -> None:
        self.dropped_citations.append(
            DroppedItem(
                subject="引用",
                reason=reason,
                message=drop_reason_message(reason),
                evidence_id=evidence_id,
                detail={"box_id": self.context.box_id},
            )
        )

    def _drop_claim(self, claim: AnswerClaim, reason: str, *, evidence_id: str | None) -> None:
        self.dropped_claims.append(
            DroppedItem(
                subject="说法",
                reason=reason,
                message=drop_reason_message(reason),
                evidence_id=evidence_id,
                detail={"text": claim.text[:120], "kind": claim.kind},
            )
        )
