"""Orchestration for task 3.6: evidence spans in, `ExperimentInfo` records out.

The pipeline, in one paragraph: split every `EvidenceSpan` into sentences (and,
only where one sentence names several samples, into clauses); label each piece
with an experiment stage and — when the paper itself distinguishes samples,
treatment groups or conditions — a group; run the rule tables over the piece;
then assemble one record per (stage, group) pair. Grouping happens *before*
values are stored, which is what keeps two treatment groups out of one record.

Everything a record reports is a verbatim substring of the fragment it cites.
Anything the rules did not match, or that the fragment states ambiguously, is
either absent or ``needs_review`` with a Chinese ``warnings`` entry naming the
record and field in question, so the outcome is ``partial`` rather than a
success that quietly overstates coverage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from ..parsing.models import (
    EvidenceSpan,
    Paper,
    ProcessingStatus,
    ReviewStatus,
    new_id,
    utc_now,
)
from ..parsing.store import PaperStore, StoreError
from . import rules
from .errors import (
    INPUT_UNREADABLE,
    NO_EXPERIMENT_INFO,
    ExtractionError,
    box_context_error,
    cross_box_error,
)
from .models import (
    ExperimentInfo,
    ExtractionResult,
    StructuredValue,
    Variable,
    limitation_key,
    name_key,
    research_object_key,
)
from .values import CJK_RE, Quantity, normalize_space, parse_quantity
from .variables import VariableHit, data_type_for, variable_hits

_RULE_TABLES: tuple[tuple[str, tuple[rules.ValueRule, ...]], ...] = (
    ("materials", rules.MATERIAL_RULES),
    ("methods", rules.METHOD_RULES),
    ("conditions", rules.CONDITION_RULES),
    ("results", rules.RESULT_RULES),
)

_CATEGORY_LABELS = {
    "materials": "材料",
    "methods": "方法",
    "variables": "变量",
    "conditions": "实验参数与条件",
    "results": "实验结果",
    "limitations": "论文陈述的局限",
    "research_object": "研究对象",
    "name": "记录名称",
}

_REVIEW_MEANING = {
    "range": "论文给出区间值，未指定单一读数",
    "approx": "论文给出近似值",
    "bound": "论文给出上下限而非单一数值",
    "uncertain": "论文给出带误差范围的数值",
    "ambiguous": "原文写法有歧义",
    "non_numeric": "论文为定性表述，无数值可标准化",
}


@dataclass
class Clause:
    """One quotable piece of paper text, with its stage and group."""

    span: EvidenceSpan
    text: str
    stage_key: str
    stage_label: str | None
    group: str | None = None
    mixed: bool = False

    @property
    def key(self) -> tuple[str, str]:
        """Which record this piece feeds.

        A sample the paper names gets one record for its own facts — grouping by
        sample first is what guarantees no value is shared between treatment
        groups, and it keeps one sample's preparation and results on one card.
        Only unnamed text is filed by experiment stage, so a paper that mixes
        samples in one sentence is never merged with a card of its own.
        """

        if self.group:
            return ("group", self.group)
        if self.mixed:
            return ("mixed", self.stage_key)
        return ("stage", self.stage_key)


@dataclass
class Item:
    """One reported fact, before it becomes a `StructuredValue`."""

    category: str
    name: str
    raw: str
    quantity: Quantity
    evidence_ids: list[str] = field(default_factory=list)
    needs_review: bool = False
    qualitative: bool = False
    rule_name: str = ""

    @property
    def dedupe_key(self) -> tuple[str, str, str]:
        return (self.category, self.name, self.raw.lower())

    def add_evidence(self, span_id: str) -> None:
        if span_id not in self.evidence_ids:
            self.evidence_ids.append(span_id)


@dataclass
class Draft:
    """Accumulated content of one record: one sample, or one unnamed stage."""

    key: tuple[str, str]
    stage_key: str
    group: str | None
    mixed: bool
    items: dict[tuple[str, str, str], Item] = field(default_factory=dict)
    hits: list[VariableHit] = field(default_factory=list)
    mixed_hits: set[tuple[str, str]] = field(default_factory=set)
    objects: list[tuple[str, str]] = field(default_factory=list)
    group_labels: list[tuple[str, str]] = field(default_factory=list)
    stage_labels: list[tuple[str, str]] = field(default_factory=list)
    span_ids: list[str] = field(default_factory=list)


@dataclass
class Study:
    """Everything read from one paper, before records are assembled."""

    clauses: list[Clause]
    drafts: dict[tuple[str, str], Draft]
    limitations: list[tuple[str, str, str | None]]  # (text, span_id, group)
    objects: list[tuple[str, str]]
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# entry points

def extract_experiments(
    paper: Paper | None,
    spans: Sequence[EvidenceSpan],
    *,
    box_id: str | None = None,
) -> ExtractionResult:
    """Extract `ExperimentInfo` records for one paper of one box.

    `box_id` is required and validated like every other box-scoped write; a
    missing scope is `failed` + `BOX_CONTEXT_REQUIRED`, not an exception.
    """

    from ..boxscope.context import normalize_box_id

    scoped = normalize_box_id(box_id)
    if not scoped:
        return _failure(box_context_error(box_id), box_id=None, paper_id=None)
    if paper is None:
        return _failure(cross_box_error(None), box_id=scoped, paper_id=None)
    if paper.box_id != scoped:
        # Same answer as "unknown paper": never confirm another box's holdings.
        return _failure(cross_box_error(paper.id), box_id=scoped, paper_id=paper.id)

    own = [
        span
        for span in spans
        if span.paper_id == paper.id and span.box_id == scoped and span.text.strip()
    ]
    if not own:
        return _failure(
            ExtractionError(
                INPUT_UNREADABLE,
                details={"paper_id": paper.id, "span_count": len(list(spans))},
            ),
            box_id=scoped,
            paper_id=paper.id,
        )

    study = _read_paper(own)
    records = _build_records(study, box_id=scoped, paper_id=paper.id)
    if not records:
        return _failure(
            ExtractionError(
                NO_EXPERIMENT_INFO,
                details={
                    "paper_id": paper.id,
                    "span_count": len(own),
                    "source_type": paper.source_type,
                },
            ),
            box_id=scoped,
            paper_id=paper.id,
        )

    warnings = _warnings_for(study, records)
    return ExtractionResult(
        status=(
            ProcessingStatus.COMPLETED
            if not warnings
            else ProcessingStatus.PARTIAL
        ),
        box_id=scoped,
        paper_id=paper.id,
        records=records,
        warnings=warnings,
    )


def extract_from_store(
    store: PaperStore,
    *,
    box_id: str,
    paper_id: str,
) -> ExtractionResult:
    """Same extraction, reading only the stored paper of one box.

    A missing paper or a paper of another box comes back as `failed` with
    `CROSS_BOX_REFERENCE`, never as an empty success and never as a traceback.
    """

    try:
        item = store.require(paper_id)
    except StoreError:
        return _failure(cross_box_error(paper_id), box_id=box_id, paper_id=paper_id)
    return extract_experiments(item.paper, item.spans, box_id=box_id)


def extract_from_payload(
    payload: dict,
    *,
    box_id: str,
    paper_id: str,
) -> ExtractionResult:
    """Convenience for the CLI: a `PaperStore.export()` document in, records out."""

    return extract_from_store(PaperStore.load(payload), box_id=box_id, paper_id=paper_id)


# ---------------------------------------------------------------------------
# reading

def _read_paper(spans: Sequence[EvidenceSpan]) -> Study:
    clauses = _clauses(spans)
    study = Study(clauses=clauses, drafts={}, limitations=[], objects=[])
    _collect(study)
    return study


def _clauses(spans: Sequence[EvidenceSpan]) -> list[Clause]:
    """Sentences, split into clauses only where one sentence names >1 sample."""

    codes: list[str] = []
    for span in spans:
        for sentence in rules.split_sentences(span.text):
            for code in rules.code_definitions(sentence):
                if code not in codes:
                    codes.append(code)
    split_stages = _marker_split_stages(spans)

    clauses: list[Clause] = []
    for span in spans:
        for sentence in rules.split_sentences(span.text):
            stage_key, stage_label = rules.stage_of(sentence) or ("unspecified", None)
            markers = _markers(sentence, codes, split_stages)
            pieces = rules.split_clauses(sentence) if len(markers) >= 2 else [sentence]
            for piece in pieces:
                piece = normalize_space(piece).strip(" ,，")
                if len(piece) < 4:
                    continue
                piece_markers = (
                    _markers(piece, codes, split_stages) if len(markers) >= 2 else markers
                )
                clauses.append(
                    Clause(
                        span=span,
                        text=piece,
                        stage_key=stage_key,
                        stage_label=stage_label,
                        group=piece_markers[0] if len(piece_markers) == 1 else None,
                        mixed=len(piece_markers) >= 2,
                    )
                )
    return clauses


def _markers(text: str, codes: list[str], split_stages: set[str]) -> list[str]:
    """Sample / treatment-group labels this piece of text names.

    Codes win over condition phrasings; a group word ("control group", "对照组")
    is a label of its own. Nothing is invented when none of them appears.
    """

    hits = rules.codes_mentioned(text, codes) if len(set(codes)) >= 2 else []
    if hits:
        return hits
    stage_key = (rules.stage_of(text) or ("unspecified", None))[0]
    if stage_key in split_stages:
        markers = rules.condition_groups(text)
        if markers:
            return markers
    named = rules.named_group(text)
    return [named] if named else []


def _marker_split_stages(spans: Sequence[EvidenceSpan]) -> set[str]:
    """Stages whose condition phrasings really distinguish samples (>= 2)."""

    by_stage: dict[str, set[str]] = {}
    for span in spans:
        for sentence in rules.split_sentences(span.text):
            stage_key = (rules.stage_of(sentence) or ("unspecified", None))[0]
            for marker in rules.condition_groups(sentence):
                by_stage.setdefault(stage_key, set()).add(normalize_space(marker).lower())
    return {stage for stage, values in by_stage.items() if len(values) >= 2}


def _collect(study: Study) -> None:
    """Run the rule tables over every clause and fill the per-record drafts."""

    for clause in study.clauses:
        items, hits = _rule_hits(clause)
        if clause.stage_key == "unspecified":
            inferred = _infer_stage(items)
            if inferred:
                clause.stage_key = inferred

        draft = study.drafts.setdefault(
            clause.key, Draft(clause.key, clause.stage_key, clause.group, clause.mixed)
        )
        if clause.span.id not in draft.span_ids:
            draft.span_ids.append(clause.span.id)
        # A label only names a record when the same sentence also states a fact:
        # a running title mentioning "Kinetics" must not become a record name.
        if items or hits:
            if clause.group and (clause.group, clause.span.id) not in draft.group_labels:
                draft.group_labels.append((clause.group, clause.span.id))
            if clause.stage_label and (clause.stage_label, clause.span.id) not in draft.stage_labels:
                draft.stage_labels.append((clause.stage_label, clause.span.id))

        for item in items:
            key = item.dedupe_key
            stored = draft.items.get(key)
            if stored is None:
                draft.items[key] = item
            else:
                stored.add_evidence(item.evidence_ids[0])
                stored.needs_review = stored.needs_review or item.needs_review
                if item.needs_review:
                    stored.needs_review = True

        for hit in hits:
            identity = (hit.role, hit.name.lower())
            if not any((other.role, other.name.lower()) == identity for other in draft.hits):
                draft.hits.append(hit)
            if clause.mixed:
                draft.mixed_hits.add(identity)

        is_limitation = rules.limitation_marker(clause.text) is not None
        if not is_limitation:
            for candidate in rules.object_candidates(clause.text):
                draft.objects.append((candidate, clause.span.id))
                study.objects.append((candidate, clause.span.id))

        if is_limitation:
            entry = (clause.text, clause.span.id, clause.group)
            if entry[0].lower() not in [item[0].lower() for item in study.limitations]:
                study.limitations.append(entry)


def _rule_hits(clause: Clause) -> tuple[list[Item], list[VariableHit]]:
    """Everything one clause states, before it is filed under a record.

    A sentence whose only job is to state a limitation is not also read as an
    experiment description: its wording goes to `limitations`, verbatim, and the
    numbers inside it are not promoted into conditions or variables.
    """

    if rules.limitation_marker(clause.text):
        return [], []

    items: list[Item] = []
    for category, table in _RULE_TABLES:
        if category == "methods" and not rules.narrates_procedure(clause.text):
            continue
        for rule in table:
            for match in rule.match(clause.text):
                raw = normalize_space(match.group("value"))
                if category == "materials":
                    # Noun phrases only: "a second batch" counts runs, not reagents.
                    raw = rules.trim_phrase(raw)
                    if not rules.names_entity(raw):
                        continue
                if not raw:
                    continue
                name = (
                    rules.standardize(raw)
                    if rule.name_from_value or rule.name == "material"
                    else rule.name
                )
                item = Item(
                    category,
                    name,
                    raw,
                    parse_quantity(raw),
                    # Materials and methods name a substance or a procedure; the
                    # numbers inside such a phrase ("0.1 M HCl") describe it, and
                    # normalising them would claim a measured quantity the paper
                    # reported for something else.
                    qualitative=(
                        rule.qualitative
                        or rule.name_from_value
                        or category in ("materials", "methods")
                    ),
                    rule_name=rule.name,
                )
                item.add_evidence(clause.span.id)
                if clause.mixed:
                    item.needs_review = True
                items.append(item)
    return items, variable_hits(clause.text)


def _infer_stage(items: Sequence[Item]) -> str | None:
    """Stage implied by the standard fields a clause states, if unanimous.

    Which stage a field name belongs to is our table's property, not a claim
    about the paper, so this only files a value under a different card: it never
    adds a fact the fragments do not state.
    """

    votes: dict[str, int] = {}
    for item in items:
        stage = rules.STAGE_BY_FIELD.get(item.rule_name) or rules.STAGE_BY_FIELD.get(item.name)
        if stage:
            votes[stage] = votes.get(stage, 0) + 1
    if not votes:
        return None
    ranked = sorted(votes.items(), key=lambda entry: (-entry[1], entry[0]))
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


# ---------------------------------------------------------------------------
# assembling

def _build_records(study: Study, *, box_id: str, paper_id: str) -> list[ExperimentInfo]:
    # Drafts are created while clauses are read in document order, so the cards
    # come out in the order the paper states them.
    records: list[ExperimentInfo] = []
    for draft in study.drafts.values():
        if not draft.items and not draft.hits:
            continue
        records.append(_build_record(study, draft, box_id=box_id, paper_id=paper_id))

    if any(key[0] == "group" for key in study.drafts):
        for key, draft in study.drafts.items():
            if key[0] != "stage":
                continue
            group_sensitive = [
                item
                for item in draft.items.values()
                if item.category in ("conditions", "results")
            ]
            if not group_sensitive:
                continue
            study.notes.append(
                "论文按样品或处理组区分记录，但有一段正文没有标注具体组别，"
                "其中的取值（"
                + _preview("、".join(f"{item.name}={item.raw}" for item in group_sensitive[:3]))
                + "）未归入任何组，请人工核对。"
            )

    if not records and study.limitations:
        records.append(_limitation_only_record(study, box_id=box_id, paper_id=paper_id))
    return records


def _build_record(
    study: Study, draft: Draft, *, box_id: str, paper_id: str
) -> ExperimentInfo:
    record = ExperimentInfo(
        id=new_id(),
        schema_version="1.0",
        box_id=box_id,
        paper_id=paper_id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    _set_name(record, draft)
    items = list(draft.items.values())
    conflicts = _conflicting_names(items)

    for item in sorted(items, key=lambda entry: (entry.category, entry.name, entry.raw.lower())):
        entry = _to_value(item)
        if item.name in conflicts or item.needs_review:
            entry.review_status = ReviewStatus.NEEDS_REVIEW.value
        getattr(record, item.category).append(entry)

    numeric_names = {item.name for item in items if item.quantity.normalizable}
    for hit in draft.hits:
        flagged = (hit.role, hit.name.lower()) in draft.mixed_hits
        variable = Variable(
            name=hit.name,
            raw_value=hit.raw,
            role=hit.role,
            data_type=data_type_for(hit, numeric_names),
            evidence_ids=_hit_evidence(study, draft, hit),
            review_status=(
                ReviewStatus.NEEDS_REVIEW.value if flagged else hit.review_status
            ),
        )
        record.variables.append(variable)

    _set_research_object(record, draft, study)
    _set_limitations(record, draft, study)
    record.refresh_evidence_ids()
    record.review_status = _record_review_status(record)
    return record


def _limitation_only_record(
    study: Study, *, box_id: str, paper_id: str
) -> ExperimentInfo:
    record = ExperimentInfo(
        id=new_id(),
        schema_version="1.0",
        box_id=box_id,
        paper_id=paper_id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    _set_limitations(record, Draft(("stage", "unspecified"), "unspecified", None, False), study)
    record.refresh_evidence_ids()
    record.review_status = ReviewStatus.PENDING.value
    return record


def _set_name(record: ExperimentInfo, draft: Draft) -> None:
    """`name` from the paper's own group / stage words, both cited.

    A single-word stage cue ("Langmuir", "pseudo-") is not a name: it would make
    one card per incidental mention. Group labels always count, because the paper
    wrote them to tell samples apart.
    """

    parts: list[str] = []
    evidence: list[str] = []
    for bucket, substantive_only in ((draft.group_labels, False), (draft.stage_labels, True)):
        for label, span_id in bucket:
            if label in parts or (substantive_only and not _label_worthy(label)):
                continue
            parts.append(label)
            if span_id not in evidence:
                evidence.append(span_id)
            break
        if len(parts) == 2:
            break
    if not parts:
        return
    record.name = parts[0] if len(parts) == 1 else f"{parts[0]}（{parts[1]}）"
    record.set_field_evidence(name_key(), evidence)


def _label_worthy(label: str) -> bool:
    if " " in label.strip():
        return len(label.split()) >= 2
    return len(label) >= 12 or (CJK_RE.search(label) and len(label) >= 4)


def _to_value(item: Item) -> StructuredValue:
    quantity = item.quantity
    if item.qualitative:
        # A phrase, not a measurement: no unit and no normalised number to fake,
        # and nothing numeric left to review.
        return StructuredValue(
            name=item.name,
            raw_value=item.raw,
            normalized_value=None,
            normalized_unit=None,
            unit=None,
            evidence_ids=list(item.evidence_ids),
            review_status=ReviewStatus.PENDING.value,
        )
    exact = quantity.normalizable
    return StructuredValue(
        name=item.name,
        raw_value=item.raw,
        normalized_value=quantity.number if exact else None,
        normalized_unit=quantity.normalized_unit if exact else None,
        unit=quantity.unit_raw,
        evidence_ids=list(item.evidence_ids),
        review_status=quantity.review_status,
    )


def _conflicting_names(items: Sequence[Item]) -> set[str]:
    """Standard names whose *reported quantity* the paper states twice, differently.

    Two qualitative entries under one name (BET and XRD as characterisation
    techniques) are two facts, not a contradiction, so only number-bearing
    reports are compared. Averaging or picking one of two reported numbers would
    put a value in the box that the paper never wrote.
    """

    raws: dict[tuple[str, str], set[str]] = {}
    for item in items:
        if item.quantity.kind == "non_numeric":
            continue
        raws.setdefault((item.category, item.name), set()).add(item.raw.lower())
    return {name for (_category, name), values in raws.items() if len(values) >= 2}


def _hit_evidence(study: Study, draft: Draft, hit: VariableHit) -> list[str]:
    """Fragments that actually contain this variable's wording."""

    out: list[str] = []
    for clause in study.clauses:
        if clause.key != draft.key:
            continue
        if normalize_space(hit.raw).lower() in clause.text.lower():
            if clause.span.id not in out:
                out.append(clause.span.id)
    return out or list(draft.span_ids[:1])


def _set_research_object(
    record: ExperimentInfo, draft: Draft, study: Study
) -> None:
    pool = draft.objects or study.objects
    if not pool:
        return
    best, evidence, ambiguous = _rank_objects(pool)
    record.research_object = best
    record.set_field_evidence(research_object_key(), evidence)
    if ambiguous:
        record.review_status = ReviewStatus.NEEDS_REVIEW.value


def _rank_objects(pool: Sequence[tuple[str, str]]) -> tuple[str, list[str], bool]:
    """Most-cited wording of the research object, plus whether it was contested.

    Frequency only breaks a tie between the paper's own phrasings, and a contest
    is always reported for review rather than swallowed.
    """

    buckets: dict[str, tuple[str, list[str]]] = {}
    for candidate, span_id in pool:
        # Case-insensitive: a title-cased heading and a sentence state the same
        # object and must not be reported as two competing phrasings.
        key = normalize_space(candidate).lower()
        text, ids = buckets.get(key, (candidate, []))
        if span_id not in ids:
            ids.append(span_id)
        buckets[key] = (text, ids)
    ranked = sorted(
        buckets.values(),
        key=lambda entry: (-len(entry[1]), _object_priority(entry[0]), entry[0].lower()),
    )
    best = ranked[0]
    return best[0], list(best[1]), len(buckets) > 1


def _object_priority(candidate: str) -> float:
    """Prefer a phrase that names both target and material over a bare noun."""

    lowered = candidate.lower()
    score = 0.0
    if " " in lowered and len(lowered) >= 12:
        score -= 1.0
    return score


def _set_limitations(record: ExperimentInfo, draft: Draft, study: Study) -> None:
    """Study-wide statements go on every record; group-specific ones stay put."""

    for text, span_id, group in study.limitations:
        if group is not None and group != draft.group:
            continue
        if any(existing.lower() == text.lower() for existing in record.limitations):
            continue
        index = len(record.limitations)
        record.limitations.append(text)
        record.set_field_evidence(limitation_key(index), [span_id])


def _record_review_status(record: ExperimentInfo) -> str:
    if any(entry.needs_review for entry in record.entries()):
        return ReviewStatus.NEEDS_REVIEW.value
    if record.review_status == ReviewStatus.NEEDS_REVIEW.value:
        return ReviewStatus.NEEDS_REVIEW.value
    return ReviewStatus.PENDING.value


# ---------------------------------------------------------------------------
# warnings

def _warnings_for(study: Study, records: Sequence[ExperimentInfo]) -> list[str]:
    warnings: list[str] = list(study.notes)

    for clause in study.clauses:
        if clause.mixed:
            warnings.append(
                "同一句中列出多个样品或处理组（"
                + _preview(clause.text)
                + "），无法判定各数值归属，已单独成条并标记 needs_review。"
            )

    for record in records:
        label = _record_label(record)
        missing = record.missing_categories()
        if missing:
            warnings.append(
                f"{label}缺少{'、'.join(missing)}：正文片段中没有对应表述，字段按约定留空。"
            )
        for category in ("materials", "methods", "conditions", "results"):
            entries = list(getattr(record, category))
            conflicted = {
                name
                for name, group in _group_by_name(entries)
                if len({(entry.raw_value or "").lower() for entry in group if _is_numeric(entry)}) >= 2
            }
            for entry in entries:
                if entry.review_status != ReviewStatus.NEEDS_REVIEW.value:
                    continue
                if entry.name in conflicted:
                    continue  # reported once below, with all its wording
                warnings.append(
                    f"{label}的{_CATEGORY_LABELS[category]}「{entry.name}」原文表达"
                    f"「{entry.raw_value}」标记为 needs_review：{_review_meaning(entry)}。"
                )
            for name, group in _group_by_name(entries):
                numeric = [entry for entry in group if _is_numeric(entry)]
                if name in conflicted:
                    values = "、".join(f"「{entry.raw_value}」" for entry in numeric)
                    warnings.append(
                        f"{label}的{_CATEGORY_LABELS[category]}「{name}」有 {len(numeric)} 种原文表达"
                        f"（{values}），已分别保留，未取平均、未换算，请核对是否属于不同样品或条件。"
                    )
        for variable in record.variables:
            if variable.review_status != ReviewStatus.NEEDS_REVIEW.value:
                continue
            reason = (
                "片段只说明它被测定，未说明是自变量、因变量还是控制量"
                if variable.role == "other"
                else "分组归属不明确"
            )
            warnings.append(
                f"{label}的变量「{variable.name}」角色标记为 {variable.role}，"
                f"needs_review：{reason}。"
            )
        if record.review_status == ReviewStatus.NEEDS_REVIEW.value and not any(
            entry.needs_review for entry in record.entries()
        ):
            warnings.append(f"{label}的研究对象在论文中有多种表述，已按引用次数取用，请人工核对。")

    if not study.limitations:
        warnings.append(
            "正文片段中没有论文明确陈述的局限表述，所有记录的 limitations 返回 []；"
            "未根据领域常识补写局限。"
        )
    return _dedupe(warnings)


def _group_by_name(entries: Sequence[StructuredValue]) -> list[tuple[str, list[StructuredValue]]]:
    buckets: dict[str, list[StructuredValue]] = {}
    for entry in entries:
        buckets.setdefault(entry.name, []).append(entry)
    return sorted(buckets.items())


def _is_numeric(entry: StructuredValue) -> bool:
    """True when the entry reports a number, not a qualitative statement."""

    return bool(entry.raw_value) and parse_quantity(entry.raw_value).kind != "non_numeric"


def _review_meaning(entry: StructuredValue) -> str:
    quantity = parse_quantity(entry.raw_value or "")
    if quantity.reason:
        return quantity.reason
    if quantity.kind == "exact":
        return "同一句列出多个样品或处理组，数值归属待人工核对"
    return _REVIEW_MEANING.get(quantity.kind, "表述不明确")


def _record_label(record: ExperimentInfo) -> str:
    if record.name:
        return f"记录「{record.name}」"
    if record.research_object:
        return f"记录「{record.research_object}」"
    return f"实验记录 {record.id[:8]}"


def _dedupe(items: Sequence[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _preview(text: str, limit: int = 70) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def _failure(exc: ExtractionError, *, box_id: str | None, paper_id: str | None) -> ExtractionResult:
    """Failed means no records: an empty success would be a lie."""

    return ExtractionResult(
        status=ProcessingStatus.FAILED,
        box_id=box_id,
        paper_id=paper_id,
        records=[],
        warnings=[],
        error=exc.error_info,
    )
