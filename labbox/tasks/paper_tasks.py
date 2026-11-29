"""The three paper-facing handlers: summary, extraction, comparison (task 4.5).

All three read only the ``EvidenceSpan``s of the requested box, and all three follow
task 4.3's grounding rule: a statement is a literal slice of the span it cites, handed
back by :func:`labbox.qa.verify.verbatim_quote`. That is what makes a summary line or a
comparison cell checkable against the PDF — and it is why an empty field stays empty
instead of being filled with what a similar paper usually reports.

Extraction is delegated to :func:`labbox.extraction.extract_from_store` (task 3.6)
rather than re-implemented here, so there is exactly one set of rules producing
``ExperimentInfo``, and its ``EXTRACT_*`` codes and wording reach the UI unchanged.
Comparison then reads those same records — which is also where its units and evidence
ids come from — and labels each row with task 3.7's ``label_for``, so a table column
and a card row never name the same parameter differently.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from labbox.boxscope.context import BoxContext
from labbox.experiments.card import MISSING_VALUE, label_for, review_label
from labbox.extraction.extractor import extract_from_store
from labbox.extraction.models import ExperimentInfo
from labbox.parsing.models import (
    EvidenceSpan,
    ProcessingStatus,
    ReviewStatus,
    new_id,
)
from labbox.qa.models import KIND_PAPER_FACT, AnswerClaim, ConflictReport, ConflictValue
from labbox.qa.verify import split_sentences

from .analysis import PAPER_COMPARISON, AnalysisResult, AnalysisStore
from .errors import TASK_INPUT_REQUIRED, TASK_NO_EVIDENCE, TaskError
from .evidence import EvidenceBroker
from .models import (
    ComparisonDimension,
    ComparisonValue,
    NeedsInput,
    PaperComparison,
    PaperSummary,
    TaskRequest,
    TaskResult,
)

# The buckets of a summary, each with the sections that state it and the cues that
# identify it inside those sections. A cue only chooses *which* sentence to quote; it
# never decides what the sentence says, so nothing here paraphrases.
_QUESTION_CUES = re.compile(
    r"目的|目标|旨在|考察|研究(?:了|以|旨在)|为(?:评估|研究|考察|了解)|探索|"
    r"\b(?:aim|aims|objective|objectives|purpose|goal|therefore (?:develop|investigat)"
    r"|in this (?:study|work)|the present study)\b",
    re.IGNORECASE,
)
_METHOD_CUES = re.compile(
    r"制备|热解|煅烧|炭化|研磨|过筛|混合|振荡|离心|干燥|表征|滴定|调节|采用|使用|"
    r"\b(?:prepared|pyrolysis|pyrolyzed|pyrolysed|calcined|milled|ground|sieved|mixed"
    r"|shaken|stirred|centrifuged|dried|characteri[sz]ed|titrated|conducted|carried out)\b",
    re.IGNORECASE,
)
_FINDING_CUES = re.compile(
    r"表明|显示|结果|达到|提高|降低|优于|吸附量|去除率|拟合|最佳|"
    r"\b(?:result|indicate|demonstrat|showed|shows|reached|achieved|found|revealed"
    r"|suggest|was higher|was lower|outperform)\b",
    re.IGNORECASE,
)
_LIMITATION_CUES = re.compile(
    r"局限|不足|尚未|未系统|有待|需要进一步|仅限|谨慎|无法|未能|"
    r"\b(?:limitation|however|remains|unclear|caution|further stud|was not|were not"
    r"|could not|did not|only applies)\b",
    re.IGNORECASE,
)
# A finding is worth quoting only if it states a measurement or a conclusion word;
# this decides which candidate sentence wins when a section has several.
_MEASUREMENT_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|mg|µg|g/|mol|°C|℃|mg/g|m2/g|m²/g|ppm|mg/L)")

MAX_STATEMENTS_PER_FIELD = 3

# Which canonical sections feed which summary bucket, from `parsing/segment.py`'s
# `SECTION_LABELS` vocabulary. A span whose section is `None` can still be quoted —
# only through the cue rules, never through a section guess.
_BUCKETS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("research_question", ("Abstract", "Introduction")),
    ("methods", ("Methods",)),
    ("key_findings", ("Results", "Discussion", "Conclusions")),
)

# Card buckets that become comparison rows, in display order.
DIMENSION_BUCKETS = (
    ("conditions", "实验条件"),
    ("variables", "变量"),
    ("results", "实验结果"),
    ("materials", "材料"),
    ("methods", "方法"),
)
# Rows whose values may be compared numerically, so a unit clash blocks a conclusion.
NUMERIC_BUCKETS = ("conditions", "results", "variables")


# --- paper_summary -----------------------------------------------------------


def run_paper_summary(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
) -> TaskResult:
    """Summarise the requested papers field by field, each field citing its own span."""

    summaries: list[PaperSummary] = []
    claims: list[AnswerClaim] = []
    warnings: list[str] = []
    errors: list[Any] = []
    for paper_id in request.paper_ids:
        paper = broker.require_paper(paper_id)
        spans = broker.spans_of_paper(paper_id)
        title = paper.title or paper_id
        if not spans:
            # Task 3.6's own wording: a paper with no body spans cannot be
            # summarised, and saying so is better than returning an empty card.
            warnings.append(f"《{title}》：正文片段为空，未生成总结字段。")
            continue
        summary = _summarize(paper_id, title, spans, broker)
        summaries.append(summary)
        claims.extend(_summary_claims(summary))
        if summary.missing_fields:
            warnings.append(
                f"《{title}》的总结未确认：{'、'.join(summary.missing_fields)}"
                "（当前盒子内的片段未报告，字段留空）。"
            )

    if not summaries:
        return TaskResult.refused(
            task_type="paper_summary",
            box_id=context.box_id,
            error=TaskError(
                TASK_NO_EVIDENCE,
                message="当前课题盒子内的论文没有可引用的正文片段，未生成总结。",
                details={"box_id": context.box_id, "paper_ids": list(request.paper_ids)},
            ).error_info,
            request_id=request.request_id,
        )

    status = ProcessingStatus.COMPLETED if not warnings and not errors else ProcessingStatus.PARTIAL
    return TaskResult.ok(
        task_type="paper_summary",
        box_id=context.box_id,
        status=status,
        data={
            "summaries": [item.to_dict() for item in summaries],
            "paper_ids": [item.paper_id for item in summaries],
            "verification": broker.verification().to_dict(),
        },
        answer=render_summary_answer(summaries),
        claims=claims,
        warnings=warnings,
        citations=broker.citations(),
        request_id=request.request_id,
    )


def _summarize(
    paper_id: str,
    title: str,
    spans: list[EvidenceSpan],
    broker: EvidenceBroker,
) -> PaperSummary:
    summary = PaperSummary(paper_id=paper_id, title=title)
    for bucket, sections in _BUCKETS:
        chosen = _claims_for(bucket, spans, broker, sections)
        if bucket == "research_question":
            summary.research_question = chosen[0] if chosen else None
        else:
            setattr(summary, bucket, chosen)
    summary.limitations = _claims_for("limitations", spans, broker, ())

    summary.refresh_evidence_ids()
    for label, present in (
        ("研究问题", summary.research_question),
        ("方法", summary.methods),
        ("主要发现", summary.key_findings),
        ("局限", summary.limitations),
    ):
        if not present:
            summary.missing_fields.append(label)
    if not summary.evidence_ids:
        summary.review_status = ReviewStatus.NEEDS_REVIEW.value
    return summary


def _claims_for(
    bucket: str,
    spans: list[EvidenceSpan],
    broker: EvidenceBroker,
    sections: Sequence[str],
) -> list[AnswerClaim]:
    """Up to ``MAX_STATEMENTS_PER_FIELD`` verbatim sentences for one summary field."""

    cue = {
        "research_question": _QUESTION_CUES,
        "methods": _METHOD_CUES,
        "key_findings": _FINDING_CUES,
        "limitations": _LIMITATION_CUES,
    }[bucket]
    relevance = {
        "research_question": 0.9,
        "methods": 0.7,
        "key_findings": 0.8,
        "limitations": 0.5,
    }[bucket]
    # An unlabelled leading span is nearly always the abstract: pasted manuscripts
    # often write "摘要：…" inline, so the heading never becomes its own section. The
    # cue still has to match, so this widens the pool without widening the claim.
    unlabelled_ok = bucket == "research_question"
    pool = [
        span
        for span in spans
        if not sections
        or span.section in sections
        or (unlabelled_ok and span.section is None)
    ]
    ranked = sorted(pool, key=lambda span: 0 if _MEASUREMENT_RE.search(span.text) else 1)

    out: list[AnswerClaim] = []
    for span in ranked:
        for sentence in split_sentences(span.text):
            # An inline "摘要：…" heading is part of the same sentence on paste; the
            # label is dropped from the quote, never from the source.
            quote = re.sub(r"^(?:摘\s*要|Abstract)\s*[:：]\s*", "", sentence)
            if not cue.search(quote):
                continue
            index = broker.cite_span(span, quote=quote, relevance=relevance)
            if index is None:
                # The gate refused it: the sentence is not in the span as written,
                # so it is not quoted. Nothing is reworded to make it fit.
                continue
            out.append(
                AnswerClaim(
                    kind=KIND_PAPER_FACT,
                    text=quote,
                    evidence_ids=[span.id],
                    citation_indexes=[index],
                )
            )
            break
        if len(out) >= MAX_STATEMENTS_PER_FIELD:
            break
    if not out and bucket == "methods" and ranked:
        # A Methods section whose wording matched no cue still states the procedure
        # in its own first sentence; quoting it verbatim is better than a blank row.
        first = ranked[0]
        sentences = split_sentences(first.text)
        if sentences:
            index = broker.cite_span(first, quote=sentences[0], relevance=relevance)
            if index is not None:
                out.append(
                    AnswerClaim(
                        kind=KIND_PAPER_FACT,
                        text=sentences[0],
                        evidence_ids=[first.id],
                        citation_indexes=[index],
                    )
                )
    return out


def _summary_claims(summary: PaperSummary) -> list[AnswerClaim]:
    out: list[AnswerClaim] = []
    if summary.research_question:
        out.append(summary.research_question)
    out.extend(summary.methods)
    out.extend(summary.key_findings)
    out.extend(summary.limitations)
    return out


def render_summary_answer(summaries: Sequence[PaperSummary]) -> str:
    blocks: list[str] = []
    for summary in summaries:
        lines = [f"《{summary.title or summary.paper_id}》"]
        for label, value in (
            ("研究问题", summary.research_question),
            ("方法", summary.methods),
            ("主要发现", summary.key_findings),
            ("局限", summary.limitations),
        ):
            if isinstance(value, AnswerClaim):
                lines.append(f"{label}：{value.text}{_markers(value)}")
            elif value:
                lines.append(
                    f"{label}：" + "；".join(f"{item.text}{_markers(item)}" for item in value)
                )
            else:
                lines.append(f"{label}：{MISSING_VALUE}")
        lines.append(f"依据片段：{len(summary.evidence_ids)} 条")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _markers(claim: AnswerClaim) -> str:
    """The same ``[n]`` markers task 4.3 renders, so a fact points at its citation."""

    return " " + "".join(f"[{index}]" for index in claim.citation_indexes) if (
        claim.citation_indexes
    ) else ""


# --- experiment_extraction ---------------------------------------------------


def run_experiment_extraction(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any = None,
    persist: bool = True,
) -> TaskResult:
    """Extract ``ExperimentInfo`` records with task 3.6's rules.

    Re-running a task on a paper that already has cards must not invent a second,
    slightly different set of conditions, so stored cards for the same paper are
    returned as they are — their ``review_status`` may already say ``confirmed``,
    which a fresh extraction would have thrown away.
    """

    records: list[ExperimentInfo] = []
    warnings: list[str] = []
    failures: list[Any] = []
    reused = 0
    for paper_id in request.paper_ids:
        paper = broker.require_paper(paper_id)
        title = paper.title or paper_id
        stored = _stored_cards(experiments, context.box_id, paper_id)
        if stored:
            records.extend(stored)
            reused += len(stored)
            continue
        run = extract_from_store(broker.papers, box_id=context.box_id, paper_id=paper_id)
        if run.failed:
            failures.append(run.error)
            warnings.append(f"《{title}》：{run.error.message if run.error else '提取未完成'}")
            continue
        warnings.extend(run.warnings)
        if persist and experiments is not None:
            for record in run.records:
                experiments.add(record)
        records.extend(run.records)

    if not records:
        first = failures[0] if failures else None
        error = first if first is not None else TaskError(
            TASK_NO_EVIDENCE,
            message="当前课题盒子内的论文没有可提取的正文片段。",
            details={"box_id": context.box_id, "paper_ids": list(request.paper_ids)},
        ).error_info
        return TaskResult.refused(
            task_type="experiment_extraction",
            box_id=context.box_id,
            error=error,
            request_id=request.request_id,
        )

    for record in records:
        # Every id a card cites has to resolve in this box, including the ids of a
        # card that was stored earlier: a citation copied between boxes reads as
        # missing and is reported, never rendered.
        for evidence_id in record.evidence_ids:
            broker.cite_evidence(evidence_id, relevance=0.6)

    data = {
        "experiments": [record.to_dict() for record in records],
        "experiment_info_ids": [record.id for record in records],
        "reused_stored_cards": reused,
        "field_provenance": {
            record.id: {key: list(value) for key, value in record.field_evidence.items()}
            for record in records
        },
        "needs_review": [
            {
                "experiment_info_id": record.id,
                "paper_id": record.paper_id,
                "fields": [
                    f"{label_for(entry.name)}={entry.raw_value}" for entry in record.entries()
                    if entry.needs_review
                ],
            }
            for record in records
            if any(entry.needs_review for entry in record.entries())
        ],
        "verification": broker.verification().to_dict(),
    }
    status = ProcessingStatus.COMPLETED if not warnings else ProcessingStatus.PARTIAL
    return TaskResult.ok(
        task_type="experiment_extraction",
        box_id=context.box_id,
        status=status,
        data=data,
        answer=render_extraction_answer(records),
        warnings=warnings,
        citations=broker.citations(),
        request_id=request.request_id,
    )


def _stored_cards(experiments: Any, box_id: str, paper_id: str) -> list[ExperimentInfo]:
    if experiments is None:
        return []
    return list(experiments.list(box_id, paper_id=paper_id))


def render_extraction_answer(records: Sequence[ExperimentInfo]) -> str:
    lines: list[str] = []
    for record in records:
        head = record.name or record.research_object or record.paper_id
        lines.append(f"实验记录：{head}")
        for bucket in ("materials", "methods", "conditions", "variables", "results"):
            items = getattr(record, bucket)
            if not items:
                lines.append(f"{label_for(bucket)}：{MISSING_VALUE}")
                continue
            lines.append(
                f"{label_for(bucket)}："
                + "；".join(
                    f"{label_for(item.name)}={item.raw_value or MISSING_VALUE}"
                    f"（{review_label(item.review_status)}，依据 {len(item.evidence_ids)} 条片段）"
                    for item in items
                )
            )
        lines.append(
            "局限："
            + ("；".join(record.limitations) if record.limitations else MISSING_VALUE)
        )
    return "\n".join(lines)


# --- paper_comparison --------------------------------------------------------


def run_paper_comparison(
    request: TaskRequest,
    *,
    context: BoxContext,
    broker: EvidenceBroker,
    experiments: Any = None,
    analyses: AnalysisStore | None = None,
    persist: bool = True,
) -> TaskResult:
    """Compare papers dimension by dimension, each value with its own source.

    The table is the deliverable, not a verdict: unless every shared row is comparable
    and the reported conditions match, ``conclusion_allowed`` stays false and the
    answer states what each paper reported instead of which material is better.
    """

    records_by_paper: dict[str, list[ExperimentInfo]] = {}
    titles: dict[str, str | None] = {}
    warnings: list[str] = []
    for paper_id in request.paper_ids:
        paper = broker.require_paper(paper_id)
        titles[paper_id] = paper.title
        stored = _stored_cards(experiments, context.box_id, paper_id)
        cards = stored
        if not cards:
            run = extract_from_store(broker.papers, box_id=context.box_id, paper_id=paper_id)
            if run.failed:
                warnings.append(f"《{paper.title or paper_id}》：{run.error.message if run.error else '无实验记录'}")
                continue
            cards = run.records
            if persist and experiments is not None:
                for card in cards:
                    experiments.add(card)
        usable = [card for card in cards if not card.is_empty()]
        if not usable:
            warnings.append(f"《{paper.title or paper_id}》没有可用的实验记录，未参与比较。")
            continue
        records_by_paper[paper_id] = usable

    if len(records_by_paper) < 2:
        return TaskResult.refused(
            task_type="paper_comparison",
            box_id=context.box_id,
            error=TaskError(
                TASK_INPUT_REQUIRED,
                message="可比较的论文不足两篇，请补充论文或指定要比较的论文。",
                details={
                    "box_id": context.box_id,
                    "usable_papers": sorted(records_by_paper),
                    "requested": list(request.paper_ids),
                },
            ).error_info,
            needs_input=[_needs_more_papers(titles, len(records_by_paper))],
            request_id=request.request_id,
        )

    comparison = build_comparison(records_by_paper, titles, broker=broker)
    analysis_id = None
    if persist and analyses is not None:
        result = _comparison_analysis(
            context=context, comparison=comparison, titles=titles, warnings=warnings
        )
        analyses.add(result)
        analysis_id = result.id

    if not comparison.conclusion_allowed:
        warnings.append(comparison.conclusion_note or "")
    status = ProcessingStatus.COMPLETED if not warnings else ProcessingStatus.PARTIAL
    return TaskResult.ok(
        task_type="paper_comparison",
        box_id=context.box_id,
        status=status,
        data={
            "comparison": comparison.to_dict(),
            "comparison_dimensions": [row.to_dict() for row in comparison.dimensions],
            "analysis_result_id": analysis_id,
            "papers": [
                {"paper_id": paper_id, "title": titles.get(paper_id)}
                for paper_id in comparison.paper_ids
            ],
            "verification": broker.verification().to_dict(),
        },
        answer=render_comparison_answer(comparison, titles),
        warnings=[item for item in warnings if item],
        citations=broker.citations(),
        request_id=request.request_id,
    )


def build_comparison(
    records_by_paper: dict[str, list[ExperimentInfo]],
    titles: dict[str, str | None],
    *,
    broker: EvidenceBroker | None = None,
) -> PaperComparison:
    """The comparison table, from the cards' own fields, units and evidence ids."""

    paper_ids = list(records_by_paper)
    dimensions: dict[tuple[str, str], ComparisonDimension] = {}
    for paper_id, cards in records_by_paper.items():
        for card in cards:
            for bucket, _group_label in DIMENSION_BUCKETS:
                for item in getattr(card, bucket):
                    key = (bucket, item.name)
                    dimension = dimensions.setdefault(
                        key,
                        ComparisonDimension(
                            name=item.name,
                            label=label_for(item.name),
                            kind=bucket,
                        ),
                    )
                    dimension.values.append(
                        ComparisonValue(
                            paper_id=paper_id,
                            paper_title=titles.get(paper_id),
                            raw_value=item.raw_value,
                            normalized_value=item.normalized_value,
                            unit=item.unit,
                            normalized_unit=item.normalized_unit,
                            evidence_ids=list(item.evidence_ids),
                            review_status=item.review_status,
                        )
                    )

    rows = sorted(dimensions.values(), key=lambda row: (_bucket_order(row.kind), row.name))
    for row in rows:
        _assess(row, paper_ids)

    comparison = PaperComparison(
        paper_ids=paper_ids,
        dimensions=rows,
        experiment_info_ids=[
            card.id for cards in records_by_paper.values() for card in cards
        ],
    )
    comparison.unit_differences = [
        f"{row.label}：同一维度出现 {'、'.join(row.units_reported)}，未确认换算关系，不按数值比较。"
        for row in rows
        if len(row.units_reported) > 1
    ]
    comparison.condition_differences = [
        f"{row.label}：各论文报告 " + "；".join(_report_text(value) for value in row.values)
        for row in rows
        if row.kind == "conditions" and _distinct_values(row)
    ]
    incomparable = [row for row in rows if row.comparability == "not_comparable"]
    uncertain = [row for row in rows if row.comparability == "needs_confirmation"]
    comparison.comparability_status = (
        "not_comparable" if incomparable else ("needs_confirmation" if uncertain else "comparable")
    )
    comparison.conclusion_allowed = (
        comparison.comparability_status == "comparable"
        and not comparison.condition_differences
    )
    comparison.conclusion_note = _conclusion_note(comparison, incomparable, uncertain)
    comparison.per_paper_reports = _per_paper_reports(rows, paper_ids, titles)
    comparison.conflicts = _conflicts(rows, broker=broker)
    if broker is not None:
        for evidence_id in comparison.evidence_ids():
            broker.cite_evidence(evidence_id, relevance=0.6)
    return comparison


def _assess(dimension: ComparisonDimension, paper_ids: Sequence[str]) -> None:
    """Per-row comparability, with the reason the row itself gives."""

    covered = set(dimension.covered_paper_ids)
    units = {
        (value.normalized_unit or value.unit or "").strip().lower()
        for value in dimension.values
    }
    units.discard("")
    dimension.units_reported = sorted(units)
    reasons: list[str] = []
    numeric = dimension.kind in NUMERIC_BUCKETS

    missing = [paper_id for paper_id in paper_ids if paper_id not in covered]
    if missing:
        reasons.append(
            f"{len(missing)} 篇论文未报告该维度，只呈现已报告论文的原值，不做推断。"
        )
    if len(dimension.values) > len(covered):
        reasons.append("同一篇论文报告了多个取值，未合并成单一数值。")
    if numeric and len(units) > 1:
        reasons.append(
            "单位不同（" + "、".join(dimension.units_reported) + "），"
            "未经确认的单位映射不得用于数值比较。"
        )
        dimension.comparability = "not_comparable"
    elif numeric and not units:
        reasons.append("原文未给出单位，数值不可直接比较。")
        dimension.comparability = "not_comparable"
    elif reasons:
        dimension.comparability = "needs_confirmation"
    else:
        dimension.comparability = "comparable"
    if numeric and any(value.normalized_value is None for value in dimension.values):
        reasons.append("存在无法标准化的报告值（范围或近似写法），比较按原文取值呈现。")
        if dimension.comparability == "comparable":
            dimension.comparability = "needs_confirmation"
    dimension.reasons = reasons


def _report_text(value: ComparisonValue) -> str:
    return (
        f"《{value.paper_title or value.paper_id}》报告 "
        f"{value.raw_value or MISSING_VALUE}（{review_label(value.review_status)}）"
    )


def _distinct_values(dimension: ComparisonDimension) -> bool:
    seen = {
        str(value.normalized_value if value.normalized_value is not None else value.raw_value)
        for value in dimension.values
    }
    return len(seen) > 1


def _per_paper_reports(
    rows: Sequence[ComparisonDimension],
    paper_ids: Sequence[str],
    titles: dict[str, str | None],
) -> list[dict[str, Any]]:
    """What each paper said, kept per paper: the view shown when comparing is refused."""

    return [
        {
            "paper_id": paper_id,
            "title": titles.get(paper_id),
            "reported": {
                row.name: [
                    {
                        "value": value.raw_value,
                        "unit": value.unit,
                        "review_status": value.review_status,
                        "evidence_ids": list(value.evidence_ids),
                    }
                    for value in row.values
                    if value.paper_id == paper_id
                ]
                for row in rows
                if any(value.paper_id == paper_id for value in row.values)
            },
            "evidence_ids": sorted(
                {
                    evidence_id
                    for row in rows
                    for value in row.values
                    if value.paper_id == paper_id
                    for evidence_id in value.evidence_ids
                }
            ),
        }
        for paper_id in paper_ids
    ]


def _conflicts(
    rows: Sequence[ComparisonDimension],
    *,
    broker: EvidenceBroker | None,
) -> list[ConflictReport]:
    """Task 4.3's ``ConflictReport`` for each row whose papers disagree.

    Reported, never resolved: every side keeps its own value, unit, evidence id and
    locator, and the note says nothing was judged. This is the same shape a grounded
    answer already uses for a disagreement, so one chip renderer covers both.
    """

    out: list[ConflictReport] = []
    for row in rows:
        if row.kind not in NUMERIC_BUCKETS or not _distinct_values(row):
            continue
        values = [
            ConflictValue(
                value=item.raw_value or "",
                unit=item.unit,
                evidence_id=item.evidence_ids[0] if item.evidence_ids else "",
                paper_id=item.paper_id,
                locator=_locator_of(item, broker),
                quote=item.raw_value or "",
            )
            for item in row.values
        ]
        if len({item.paper_id for item in values}) < 2:
            continue
        out.append(
            ConflictReport(
                metric=row.name,
                unit=row.units_reported[0] if len(row.units_reported) == 1 else None,
                values=values,
            )
        )
    return out


def _locator_of(item: ComparisonValue, broker: EvidenceBroker | None) -> str | None:
    if broker is None or not item.evidence_ids:
        return None
    resolved = broker.resolve(item.evidence_ids[0])
    return resolved.locator if resolved else None


def _bucket_order(bucket: str) -> int:
    return next(
        (index for index, (name, _label) in enumerate(DIMENSION_BUCKETS) if name == bucket),
        len(DIMENSION_BUCKETS),
    )


def _conclusion_note(
    comparison: PaperComparison,
    incomparable: Sequence[ComparisonDimension],
    uncertain: Sequence[ComparisonDimension],
) -> str:
    if comparison.conclusion_allowed:
        return "各维度单位与实验条件一致，可按表中数值比较。"
    blockers = [row.label or row.name for row in incomparable + uncertain]
    return (
        "本次只呈现各论文报告值，未判断材料优劣，也未合并拟合。原因："
        + ("；".join(dict.fromkeys(blockers)) or "实验条件或单位存在差异")
        + "。逐项理由见 comparison_dimensions 的 reasons。"
    )


def _comparison_analysis(
    *,
    context: BoxContext,
    comparison: PaperComparison,
    titles: dict[str, str | None],
    warnings: Sequence[str],
) -> AnalysisResult:
    """The section 9 record of a comparison, using the new ``comparison_dimensions``."""

    label = "、".join(
        filter(None, (titles.get(item) or item for item in comparison.paper_ids))
    )
    return AnalysisResult(
        id=new_id(),
        box_id=context.box_id,
        title=f"跨论文比较：{label}",
        analysis_type=PAPER_COMPARISON,
        paper_ids=list(comparison.paper_ids),
        experiment_info_ids=list(comparison.experiment_info_ids),
        comparability_status=comparison.comparability_status,
        method="逐维度对照各论文报告值，未合并数据，未跨单位换算",
        summary=comparison.conclusion_note,
        metrics=[
            {
                "name": row.name,
                "label": row.label,
                "paper_id": value.paper_id,
                "reported": value.raw_value,
                "normalized_value": value.normalized_value,
                "unit": value.unit,
                "comparability": row.comparability,
                "review_status": value.review_status,
                "evidence_ids": list(value.evidence_ids),
            }
            for row in comparison.dimensions
            for value in row.values
        ],
        limitations=[
            "未经确认的单位映射未用于数值比较；不同实验条件下的报告值不合并、不重新拟合。",
            *comparison.unit_differences,
            *comparison.condition_differences,
        ],
        warnings=list(warnings),
        evidence_ids=comparison.evidence_ids(),
        comparison_dimensions=[row.to_dict() for row in comparison.dimensions],
    )


def _needs_more_papers(
    titles: dict[str, str | None], usable: int
) -> NeedsInput:
    return NeedsInput(
        field="paper_ids",
        prompt="可比对的论文不足两篇，请再指定一篇，或先导入同一课题方向的论文。",
        reason=f"当前只有 {usable} 篇论文有可用的实验记录",
        task_type="paper_comparison",
        options=[
            {"kind": "paper", "paper_id": paper_id, "label": title or paper_id}
            for paper_id, title in titles.items()
        ],
    )


def render_comparison_answer(
    comparison: PaperComparison, titles: dict[str, str | None]
) -> str:
    header = " | ".join(
        _short(titles.get(paper_id) or paper_id) for paper_id in comparison.paper_ids
    )
    lines = [f"比较维度对照（{header}）", f"整体可比性：{comparison.comparability_status}"]
    for row in comparison.dimensions:
        cells = []
        for paper_id in comparison.paper_ids:
            values = [value for value in row.values if value.paper_id == paper_id]
            if not values:
                cells.append(MISSING_VALUE)
                continue
            cells.append(
                "／".join(
                    f"{value.raw_value or MISSING_VALUE}"
                    + (f"〔引文 {value.evidence_ids[0][:8]}〕" if value.evidence_ids else "")
                    for value in values
                )
            )
        lines.append(
            f"- {row.label}｜单位：{'、'.join(row.units_reported) or MISSING_VALUE}｜"
            + "；".join(
                f"{_short(titles.get(p) or p)}={cell}"
                for p, cell in zip(comparison.paper_ids, cells)
            )
            + f"｜{row.comparability}"
        )
    lines.append(comparison.conclusion_note or "")
    return "\n".join(item for item in lines if item)


def _short(text: str, limit: int = 24) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
