"""Translation orchestration for the paper-reading flow (task 3.5).

The unit of work is one `EvidenceSpan`: the original text and its position stay
untouched, the result lands on the same `evidence_id` / `paragraph_index`, and a
span is written only when every one of its sub-units came back. A paragraph that
fails never costs the paragraphs that already succeeded, and a retry re-sends
only the spans that still have no usable translation.

The model lives behind `TranslationClient` (client.py): this module never names a
provider and never guesses a target language.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from ..parsing.models import ErrorInfo, EvidenceSpan, ProcessingStatus, utc_now
from ..parsing.store import PaperStore
from .chunk import build_units, merge_sub_translations, pack_batches
from .client import SourceUnit, TranslationRequest, call_translate
from .errors import (
    LANGUAGE_CONFLICT,
    NO_CONTENT,
    NO_USABLE_OUTPUT,
    PAPER_NOT_FOUND,
    TARGET_EQUALS_SOURCE,
    TARGET_LANGUAGE_REQUIRED,
    UNSUPPORTED_TARGET_LANGUAGE,
    TranslationError,
)
from .models import (
    DEFAULT_SETTINGS,
    TranslationSegment,
    TranslationSettings,
    TranslationTask,
)

PLACEHOLDER_WARNING = (
    "当前翻译来自联调占位客户端（client_kind=dev_placeholder），"
    "内容不是真实模型译文，仅用于界面与状态联调。"
)

ProgressHook = Callable[[TranslationTask], None]

# Notes a run derives from its own counts. They describe the *latest* run, so a
# retry drops the previous ones instead of stacking a stale "1 段失败" under a
# task that just succeeded.
DERIVED_WARNING_MARKERS = (
    "个片段翻译失败",
    "个此前翻译完成的片段",
    "个待重试片段在当前索引中已不存在",
    "个 evidence_id 不属于该论文",
    "没有需要重试的失败片段",
)


def _drop_derived_warnings(task: TranslationTask) -> None:
    task.warnings = [
        warning
        for warning in task.warnings
        if not any(marker in warning for marker in DERIVED_WARNING_MARKERS)
    ]


def _warn(task: TranslationTask, message: str) -> None:
    """Warnings accumulate across retries; keep each statement only once."""

    if message not in task.warnings:
        task.warnings.append(message)


@dataclass
class _Selection:
    spans: list[EvidenceSpan]
    unknown_ids: list[str] = field(default_factory=list)


class TranslationService:
    """Translate one paper's evidence spans, or retry only what failed."""

    def __init__(
        self,
        store: PaperStore,
        client: Any,
        *,
        settings: TranslationSettings = DEFAULT_SETTINGS,
        progress_hook: ProgressHook | None = None,
    ) -> None:
        self.store = store
        self.client = client
        self.settings = settings
        self.progress_hook = progress_hook
        self._tasks: dict[str, TranslationTask] = {}

    # ------------------------------------------------------------------- API

    def start(
        self,
        paper_id: str,
        *,
        box_id: str,
        target_language: str,
        evidence_ids: Sequence[str] | None = None,
        overwrite_existing: bool = False,
    ) -> TranslationTask:
        """Translate `paper_id`'s spans into `target_language`.

        `target_language` deliberately has no default: it comes from the request
        or a user setting, never from a guess here. `evidence_ids` narrows the run
        to specific fragments; either way the work runs in paragraph order.
        """

        if not box_id:
            raise ValueError("box_id is required: translations are box-scoped like every other object")

        language = (target_language or "").strip()
        error = self._request_error(paper_id, box_id, language)
        if error is not None:
            task = self._empty_task(paper_id, box_id, language, error=error)
            self._tasks[task.id] = task
            return task

        paper = self.store.paper_in_box(paper_id, box_id)
        assert paper is not None
        selection = self._select(paper_id, box_id, evidence_ids)
        if not selection.spans:
            task = self._empty_task(
                paper_id,
                box_id,
                language,
                source_language=paper.language,
                error=TranslationError(
                    NO_CONTENT,
                    details={
                        "paper_id": paper_id,
                        "unknown_evidence_ids": len(selection.unknown_ids),
                    },
                ).error_info,
            )
            if selection.unknown_ids:
                task.warnings.append(_unknown_id_warning(selection.unknown_ids))
            self._tasks[task.id] = task
            return task

        task = TranslationTask(
            box_id=box_id,
            paper_id=paper_id,
            target_language=language,
            source_language=paper.language,
            client_kind=self._client_kind(),
            segments=[
                TranslationSegment(
                    evidence_id=span.id,
                    paragraph_index=span.paragraph_index,
                    target_language=language,
                    source_language=span.language,
                )
                for span in selection.spans
            ],
        )
        if selection.unknown_ids:
            task.warnings.append(_unknown_id_warning(selection.unknown_ids))
        self._tasks[task.id] = task
        self._run(task, selection.spans, overwrite_existing=overwrite_existing)
        return task

    def retry(
        self, task: TranslationTask | str, *, overwrite_existing: bool = False
    ) -> TranslationTask:
        """Re-translate only the segments that still lack a usable translation.

        Completed segments are never re-sent and never overwritten; they keep
        their stored text and their `from_existing` flag.
        """

        current = self.resolve(task)
        _drop_derived_warnings(current)
        pending_ids = [
            segment.evidence_id
            for segment in current.segments
            if segment.processing_status != ProcessingStatus.COMPLETED.value
        ]
        if not pending_ids:
            current.warnings.append("没有需要重试的失败片段，已成功片段保持不变。")
            current.touch()
            return current

        wanted = set(pending_ids)
        ordered = self._ordered_spans(current.paper_id, current.box_id)
        if not ordered:
            current.error = TranslationError(
                PAPER_NOT_FOUND,
                details={"paper_id": current.paper_id, "box_id": current.box_id},
            ).error_info
            current.processing_status = ProcessingStatus.FAILED.value
            current.touch()
            return current

        missing = len(wanted) - len(wanted.intersection(span.id for span in ordered))
        if missing > 0:
            current.warnings.append(
                f"有 {missing} 个待重试片段在当前索引中已不存在，本次跳过，其失败记录保留。"
            )
        for evidence_id in wanted:
            segment = current.segment(evidence_id)
            if segment is None:
                continue
            segment.processing_status = ProcessingStatus.QUEUED.value
            segment.error = None
            segment.translated_text = None
            segment.from_existing = False

        # Every span of the paper enters the run: the completed ones are recognised
        # and skipped, so the task reports whole-paper progress after a retry rather
        # than only the rows it re-requested.
        self._run(current, ordered, overwrite_existing=overwrite_existing)
        return current

    def get(self, task_id: str) -> TranslationTask | None:
        return self._tasks.get(task_id)

    def tasks(self, paper_id: str) -> list[TranslationTask]:
        return [task for task in self._tasks.values() if task.paper_id == paper_id]

    def resolve(self, task: TranslationTask | str) -> TranslationTask:
        """Accept a registered task id or a task rebuilt from a saved payload."""

        if isinstance(task, TranslationTask):
            self._tasks.setdefault(task.id, task)
            return task
        found = self._tasks.get(task)
        if found is None:
            raise LookupError(f"翻译任务不存在：{task}")
        return found

    # --------------------------------------------------------------- internals

    def _request_error(
        self, paper_id: str, box_id: str, language: str
    ) -> ErrorInfo | None:
        """Refuse a request that cannot produce a translation before any model call."""

        if not language:
            return TranslationError(TARGET_LANGUAGE_REQUIRED).error_info
        if language not in self.settings.supported_target_languages:
            return TranslationError(
                UNSUPPORTED_TARGET_LANGUAGE,
                details={
                    "target_language": language,
                    "supported": list(self.settings.supported_target_languages),
                },
            ).error_info
        paper = self.store.paper_in_box(paper_id, box_id)
        if paper is None:
            return TranslationError(PAPER_NOT_FOUND, details={"paper_id": paper_id}).error_info

        spans = self._ordered_spans(paper_id, box_id)
        if paper.language == language and spans and all(span.language == language for span in spans):
            return TranslationError(
                TARGET_EQUALS_SOURCE,
                details={"target_language": language, "source_language": paper.language},
            ).error_info
        return None

    def _empty_task(
        self,
        paper_id: str,
        box_id: str,
        language: str,
        *,
        error: ErrorInfo,
        source_language: str | None = None,
    ) -> TranslationTask:
        """A refused request still yields a task, but with no segments to display."""

        task = TranslationTask(
            box_id=box_id,
            paper_id=paper_id,
            target_language=language,
            source_language=source_language,
            processing_status=ProcessingStatus.FAILED.value,
            client_kind=self._client_kind(),
            error=error,
        )
        task.completed_at = task.updated_at
        return task

    def _select(
        self, paper_id: str, box_id: str, evidence_ids: Sequence[str] | None
    ) -> _Selection:
        ordered = self._ordered_spans(paper_id, box_id)
        wanted = [str(evidence_id) for evidence_id in (evidence_ids or [])]
        if not wanted:
            return _Selection(ordered)
        by_id = {span.id: span for span in ordered}
        chosen = [span for span in ordered if span.id in set(wanted)]
        unknown = [evidence_id for evidence_id in wanted if evidence_id not in by_id]
        return _Selection(chosen, unknown)

    def _ordered_spans(self, paper_id: str, box_id: str) -> list[EvidenceSpan]:
        """Paragraph order: `paragraph_index`, with stored order breaking ties.

        The parser gives the spans of one oversized paragraph the same index, so
        their position in the stored list is what keeps them in sequence.
        """

        return [span for span in self.store.spans(box_id, paper_id=paper_id) if span.paper_id == paper_id]

    def _client_kind(self) -> str:
        if getattr(self.client, "is_placeholder", False):
            return "dev_placeholder"
        name = getattr(self.client, "client_name", None)
        return str(name) if name else type(self.client).__name__

    @property
    def _limits(self) -> TranslationSettings:
        """Settings as the model call sees them.

        The dev placeholder echoes the source text, which by definition is not in
        the target language; the language guard exists to catch a model that failed
        to translate, not to fail a stand-in that is already labelled as fake.
        """

        if self.settings.language_guard and getattr(self.client, "is_placeholder", False):
            return replace(self.settings, language_guard=False)
        return self.settings

    def _run(
        self, task: TranslationTask, spans: list[EvidenceSpan], *, overwrite_existing: bool
    ) -> None:
        task.processing_status = ProcessingStatus.PROCESSING.value
        task.error = None
        task.touch()
        self._emit(task)

        pending: list[EvidenceSpan] = []
        units_by_span: dict[str, list[SourceUnit]] = {}
        reused = 0
        for span in spans:
            segment = task.segment(span.id)
            if segment is None:
                segment = TranslationSegment(
                    evidence_id=span.id,
                    paragraph_index=span.paragraph_index,
                    target_language=task.target_language,
                    source_language=span.language,
                )
                task.segments.append(segment)
            segment.source_language = span.language

            if not overwrite_existing and _is_done(span, task.target_language):
                _complete_from_existing(segment, span)
                reused += 1
                continue
            if not overwrite_existing and _holds_other_language(span):
                _fail_language_conflict(segment, span)
                continue

            units = build_units(
                evidence_id=span.id,
                paragraph_index=span.paragraph_index,
                text=span.text,
                source_language=span.language,
                settings=self._limits,
            )
            if not units:
                _fail(segment, TranslationError(
                    NO_CONTENT,
                    details={"evidence_id": span.id, "paragraph_index": span.paragraph_index},
                ).error_info)
                continue
            segment.unit_count = len(units)
            pending.append(span)
            units_by_span[span.id] = units

        self._note(task, reused)
        if pending:
            self._translate(task, pending, units_by_span)
        self._finalize(task)

    def _translate(
        self,
        task: TranslationTask,
        spans: list[EvidenceSpan],
        units_by_span: dict[str, list[SourceUnit]],
    ) -> None:
        """Send the batches, then write back only the spans that came back whole."""

        limits = self._limits
        batches = pack_batches([units_by_span[span.id] for span in spans], limits)
        span_of_unit = {unit.unit_id: span.id for span in spans for unit in units_by_span[span.id]}

        texts: dict[str, str] = {}
        errors: dict[str, ErrorInfo] = {}
        for number, units in enumerate(batches):
            for unit in units:
                segment = task.segment(span_of_unit[unit.unit_id])
                if segment is not None:
                    segment.processing_status = ProcessingStatus.PROCESSING.value
            self._emit(task)

            outcome = call_translate(
                self.client,
                TranslationRequest(
                    batch_id=f"{task.id}-{number}",
                    target_language=task.target_language,
                    units=list(units),
                    source_language=task.source_language,
                ),
                settings=limits,
            )
            texts.update(outcome.translated)
            errors.update(outcome.errors)

        for span in spans:
            segment = task.segment(span.id)
            if segment is None:
                continue
            units = units_by_span[span.id]
            failure = next(
                (errors[unit.unit_id] for unit in units if unit.unit_id in errors), None
            )
            texts_ready = [texts.get(unit.unit_id) for unit in units]
            if failure is None and all(text is not None for text in texts_ready):
                merged = merge_sub_translations([str(text) for text in texts_ready])
                span.translated_text = merged
                span.translated_language = task.target_language
                span.translation_status = ProcessingStatus.COMPLETED.value
                segment.translated_text = merged
                segment.processing_status = ProcessingStatus.COMPLETED.value
                segment.error = None
                continue
            # Nothing is written when any sub-unit is missing: a half-merged
            # paragraph would read as a silently truncated translation.
            span.translation_status = ProcessingStatus.FAILED.value
            _fail(
                segment,
                failure
                or TranslationError(
                    NO_USABLE_OUTPUT,
                    details={
                        "evidence_id": span.id,
                        "paragraph_index": span.paragraph_index,
                        "reason": "missing_unit_results",
                    },
                ).error_info,
            )

        paper = self.store.paper_in_box(task.paper_id, task.box_id)
        if paper is not None and any(
            segment.processing_status != ProcessingStatus.QUEUED.value
            and not segment.from_existing
            for segment in task.segments
        ):
            paper.updated_at = utc_now()

    def _note(self, task: TranslationTask, reused: int) -> None:
        if reused:
            task.warnings.append(
                f"已跳过 {reused} 个此前翻译完成的片段：本次未重复调用模型，也未覆盖其译文。"
            )
        if self._client_kind() == "dev_placeholder" and PLACEHOLDER_WARNING not in task.warnings:
            task.warnings.append(PLACEHOLDER_WARNING)

    def _emit(self, task: TranslationTask) -> None:
        if self.progress_hook is not None:
            self.progress_hook(task)

    def _finalize(self, task: TranslationTask) -> None:
        self._note(task, 0)
        progress = task.progress
        task.processing_status = _overall_status(progress).value
        if progress["failed"] and progress["completed"]:
            task.warnings.append(
                f"{progress['failed']} 个片段翻译失败，已保留 {progress['completed']} 个成功片段；"
                "可调用 retry 仅重试失败片段。"
            )
        elif progress["failed"]:
            task.warnings.append(
                f"{progress['failed']} 个片段翻译失败，本次没有可用译文，可重试失败片段。"
            )
        task.error = (
            _summary_error(task)
            if progress["completed"] == 0 and progress["requested"] > 0
            else None
        )
        task.warnings = list(dict.fromkeys(task.warnings))
        task.touch()
        self._emit(task)


def _complete_from_existing(segment: TranslationSegment, span: EvidenceSpan) -> None:
    segment.translated_text = span.translated_text
    segment.processing_status = ProcessingStatus.COMPLETED.value
    segment.from_existing = True
    segment.unit_count = 0
    segment.error = None


def _is_placeholder_text(text: str | None) -> bool:
    """Placeholder echoes must be replaced when a real client is configured."""

    return bool(text) and "【DEV未翻译" in str(text)


def _is_done(span: EvidenceSpan, target_language: str) -> bool:
    """A span already carrying a translation into exactly this target language.

    Keyed on the text plus `translated_language`, not on `translation_status`,
    so a reloaded index still cannot re-translate or overwrite a good result.
    """

    return bool(
        span.translated_text
        and span.translated_text.strip()
        and not _is_placeholder_text(span.translated_text)
        and span.translated_language == target_language
    )


def _holds_other_language(span: EvidenceSpan) -> bool:
    """True when the span already carries a translation in some other language."""

    return bool(
        span.translated_text
        and span.translated_text.strip()
        and not _is_placeholder_text(span.translated_text)
        and span.translated_language not in (None, "")
    )


def _fail_language_conflict(segment: TranslationSegment, span: EvidenceSpan) -> None:
    segment.translated_text = None
    segment.unit_count = 0
    _fail(segment, TranslationError(
        LANGUAGE_CONFLICT,
        details={
            "evidence_id": span.id,
            "paragraph_index": span.paragraph_index,
            "existing_language": span.translated_language,
        },
    ).error_info)


def _fail(segment: TranslationSegment, error: ErrorInfo) -> None:
    segment.processing_status = ProcessingStatus.FAILED.value
    segment.error = error


def _unknown_id_warning(unknown_ids: list[str]) -> str:
    return f"有 {len(unknown_ids)} 个 evidence_id 不属于该论文，本次未处理。"


def _overall_status(progress: dict[str, int]) -> ProcessingStatus:
    """completed / partial / failed, as the contract defines them."""

    if progress["requested"] == 0:
        return ProcessingStatus.FAILED
    if progress["failed"] == 0 and progress["pending"] == 0:
        return ProcessingStatus.COMPLETED
    if progress["completed"] > 0:
        return ProcessingStatus.PARTIAL
    return ProcessingStatus.FAILED


def _summary_error(task: TranslationTask) -> ErrorInfo:
    codes = sorted({segment.error.code for segment in task.segments if segment.error})
    return TranslationError(
        NO_USABLE_OUTPUT,
        details={
            "requested": len(task.segments),
            "failed_segments": sum(1 for segment in task.segments if segment.error),
            "segment_codes": codes,
        },
        retryable=task.retryable,
    ).error_info


def translate_paper(
    store: PaperStore,
    client: Any,
    paper_id: str,
    *,
    box_id: str,
    target_language: str,
    evidence_ids: Iterable[str] | None = None,
    settings: TranslationSettings = DEFAULT_SETTINGS,
    progress_hook: ProgressHook | None = None,
    overwrite_existing: bool = False,
) -> TranslationTask:
    """One-shot wrapper used by the reading flow and the CLI."""

    service = TranslationService(store, client, settings=settings, progress_hook=progress_hook)
    return service.start(
        paper_id,
        box_id=box_id,
        target_language=target_language,
        evidence_ids=list(evidence_ids) if evidence_ids is not None else None,
        overwrite_existing=overwrite_existing,
    )
