"""``TaskService``: one request in, one envelope out (task 4.5 orchestration).

The order is fixed, because each step exists to close one hole:

1. ``resolve_box_context`` — no box, no query. A request without a usable ``box_id``
   never reaches retrieval, so it cannot answer from anything at all (task 4.1).
2. ``route`` — the task type, the ordered plan, and whether the inputs are there.
   Rule 8 is enforced here: an undetermined type or a missing input returns
   ``needs_input`` instead of a guessed execution.
3. the handler — extraction, analysis, comparison, summary or task 4.3's answer
   service, each reading only this box.
4. the citation gate — every citation, paper, dataset and card the handler produced
   is re-read through :class:`~labbox.tasks.evidence.EvidenceBroker` before the result
   leaves this method.
5. persistence — one `QARecord` per executed task, and for a mixed request a parent
   ``task_plan`` record whose ``sub_task_ids`` point at the children, so reopening the
   plan shows the same split the response did.

A raise anywhere in 2-4 becomes a ``failed`` envelope with its own ``ErrorInfo``: the
service never lets an exception escape as a 500-shaped answer, and never reports a
clean success when one step of a plan was refused.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.boxscope.context import BoxContext, resolve_box_context
from labbox.boxscope.errors import BoxScopeError
from labbox.extraction.errors import ExtractionError
from labbox.parsing.models import ErrorInfo, ProcessingStatus, new_id
from labbox.parsing.store import PaperStore
from labbox.qa.dev_client import DevExtractiveClient
from labbox.qa.service import GroundedAnswerService
from labbox.qa.store import QAStore

from .analysis import (
    COMPARABILITY_CHECK,
    SEPARATE_ANALYSIS,
    AnalysisStore,
    run_data_analysis,
)
from .boxqa import run_box_qa
from .comparability import run_comparability_check
from .datasets import DatasetError, DatasetStore
from .errors import (
    INPUT_FIELDS,
    INPUT_PROMPTS,
    TASK_HANDLER_FAILED,
    TASK_HANDLER_UNAVAILABLE,
    TASK_INPUT_REQUIRED,
    TASK_TYPE_UNDETERMINED,
    TASK_UNSUPPORTED_TASK_TYPE,
    TaskError,
)
from .evidence import EvidenceBroker
from .models import (
    TASK_TYPES,
    NeedsInput,
    RouteDecision,
    SubTask,
    TaskRequest,
    TaskResult,
    overall_status,
    task_label,
)
from .paper_tasks import run_paper_comparison, run_paper_summary, run_experiment_extraction
from .qa import record_from_result
from .router import TaskWorkspace, route



@dataclass
class TaskService:
    """Routes and runs the five task types inside exactly one box per request."""

    papers: PaperStore
    datasets: DatasetStore | None = None
    experiments: Any = None
    analyses: AnalysisStore | None = None
    records: QAStore | None = None
    registry: Any = None
    answers: GroundedAnswerService | None = None
    answer_client: Any = None
    workspace: TaskWorkspace = field(init=False)

    def __post_init__(self) -> None:
        self.workspace = TaskWorkspace(
            papers=self.papers,
            datasets=self.datasets,
            experiments=self.experiments,
            registry=self.registry,
        )
        if self.answers is None:
            # Task 4.3's own service, with its dev placeholder unless a real client is
            # injected: there is no model endpoint in this repository, and pretending
            # otherwise would make `client_kind` lie.
            self.answers = GroundedAnswerService(
                store=self.papers,
                client=self.answer_client or DevExtractiveClient(),
                # The same box-scoped material routing just read: cards and notes are
                # legitimately part of a 盒子问答, and the registry makes task 4.3's
                # retrieval apply task 4.1's access check to this call too.
                cards=self.experiments,
                registry=self.registry,
            )

    # --- entry point ---------------------------------------------------------

    def run(self, request: TaskRequest) -> TaskResult:
        """Route, execute and record one request; never raises."""

        if request.analysis_id and request.task_type in (None, "data_analysis"):
            # A confirmation is a second request against a stored preflight; it
            # does not need the dataset/mapping inputs repeated.
            return self.confirm_fit(
                request.box_id,
                request.analysis_id,
                request.fit_confirmation or {},
                user_id=request.user_id,
                request_id=request.request_id,
            )

        try:
            context = resolve_box_context(
                request.box_id, user_id=request.user_id, registry=self.registry
            )
        except BoxScopeError as exc:
            return TaskResult.refused(
                task_type=request.task_type,
                box_id=(request.box_id or "").strip(),
                error=exc.error_info,
                request_id=request.request_id,
            )

        try:
            decision = route(request, self.workspace, box_id=context.box_id)
        except BoxScopeError as exc:
            return TaskResult.refused(
                task_type=request.task_type,
                box_id=context.box_id,
                error=exc.error_info,
                request_id=request.request_id,
            )

        if decision.needs_user_input:
            return self._refused(request, context, decision)

        if decision.is_plan:
            return self._run_plan(request, context, decision)
        return self._run_one(request, context, decision, decision.sub_tasks[0])

    # --- fit confirmation (task 5.5) ----------------------------------------

    def confirm_fit(
        self,
        box_id: str,
        analysis_id: str,
        confirmation: dict[str, Any],
        *,
        user_id: str | None = None,
        request_id: str | None = None,
    ) -> TaskResult:
        """Approve one stored fit preflight and, if it still matches, run it.

        This is a second entry point on purpose: the preflight response is not a
        token. The confirmation has to name the analysis and carry its fingerprint,
        and the preflight is rebuilt from the stored inputs before any fit code runs.
        """

        try:
            context = resolve_box_context(
                box_id, user_id=user_id, registry=self.registry
            )
        except BoxScopeError as exc:
            return TaskResult.refused(
                task_type="data_analysis",
                box_id=(box_id or "").strip(),
                error=exc.error_info,
                request_id=request_id or new_id(),
            )
        if self.datasets is None:
            return TaskResult.refused(
                task_type="data_analysis",
                box_id=context.box_id,
                error=TaskError(
                    TASK_HANDLER_UNAVAILABLE,
                    message="当前未接入数据表，拟合确认无法执行。",
                    details={"box_id": context.box_id},
                ).error_info,
                request_id=request_id or new_id(),
            )
        broker = EvidenceBroker(
            context=context, papers=self.papers, datasets=self.datasets
        )
        from .fit import confirm_fit

        return confirm_fit(
            analysis_id,
            confirmation,
            context=context,
            broker=broker,
            datasets=self.datasets,
            experiments=self.experiments,
            analyses=self.analyses,
            store=self.analyses,
            request_id=request_id,
            user_id=user_id,
        )

    # --- execution -----------------------------------------------------------

    def _run_plan(
        self, request: TaskRequest, context: BoxContext, decision: RouteDecision
    ) -> TaskResult:
        """Ordered sub-tasks, each keeping its own input, result and citations."""

        parent_id = new_id()
        parent = TaskResult(
            task_type="task_plan",
            status=ProcessingStatus.PROCESSING,
            box_id=context.box_id,
            answer_type="task_plan",
            request_id=request.request_id,
            route=decision.to_dict(),
            qa_id=parent_id,
        )
        for index, sub_task in enumerate(decision.sub_tasks):
            step = self._run_one(request, context, decision, sub_task, parent_qa_id=parent_id)
            sub_task.result = step
            parent.sub_results.append(step)
            parent.warnings.extend(
                f"[{index + 1}. {step.task_type}] {text}" for text in step.warnings
            )
        parent.status = overall_status(parent.sub_results)
        parent.needs_input = _plan_needs_input(parent.sub_results)
        parent.citations = _dedupe_citations(
            [citation for step in parent.sub_results for citation in step.citations]
        )
        parent.claims = [claim for step in parent.sub_results for claim in step.claims]
        parent.unanswered = [
            item for step in parent.sub_results for item in step.unanswered
        ]
        parent.error = next(
            (step.error for step in parent.sub_results if step.error), None
        )
        parent.answer = render_plan_answer(parent)
        parent.data = {
            "plan": [item.to_dict() for item in decision.sub_tasks],
            "sub_task_ids": [step.qa_id for step in parent.sub_results if step.qa_id],
        }
        self._save(
            parent,
            request.question,
            sub_task_ids=[step.qa_id for step in parent.sub_results if step.qa_id],
        )
        return parent

    def _run_one(
        self,
        request: TaskRequest,
        context: BoxContext,
        decision: RouteDecision,
        sub_task: SubTask,
        *,
        parent_qa_id: str | None = None,
    ) -> TaskResult:
        step_request = sub_task.request
        broker = EvidenceBroker(
            context=context, papers=self.papers, datasets=self.datasets
        )
        try:
            result = self._dispatch(step_request, context, broker, sub_task.task_type)
        except (TaskError, ExtractionError, DatasetError) as exc:
            error = _as_error_info(exc)
            result = TaskResult.refused(
                task_type=sub_task.task_type,
                box_id=context.box_id,
                error=error,
                needs_input=_needs_input_for(error, sub_task.task_type),
                request_id=step_request.request_id,
            )
        except BoxScopeError as exc:
            # Isolation failures are reported as refusals and nothing else: no
            # partial document, no citation, no cached answer.
            result = TaskResult.refused(
                task_type=sub_task.task_type,
                box_id=context.box_id,
                error=exc.error_info,
                request_id=step_request.request_id,
            )
        except Exception as exc:  # noqa: BLE001 - a handler crash is data, not a 500
            result = TaskResult.refused(
                task_type=sub_task.task_type,
                box_id=context.box_id,
                error=_as_error_info(exc),
                request_id=step_request.request_id,
            )

        result.warnings = list(result.warnings) + broker.warnings
        result.route = {
            "task_type": sub_task.task_type,
            "rule": decision.rule,
            "confidence": round(decision.confidence, 3),
            "matched_terms": list(decision.matched_terms),
            "input_segment": step_request.segment,
            "request": step_request.to_dict(),
        }
        # `_save` patches the record task 4.3 already saved for box_qa (one question,
        # one record) and creates one for every other task type.
        saved = self._save(
            result,
            step_request.segment or step_request.question or request.question,
            parent_qa_id=parent_qa_id,
            sub_task_ids=(
                [item.qa_id for item in result.sub_results if item.qa_id]
                if result.sub_results
                else ()
            ),
        )
        if saved:
            result.qa_id = saved
        return result

    def _dispatch(
        self,
        request: TaskRequest,
        context: BoxContext,
        broker: EvidenceBroker,
        task_type: str,
    ) -> TaskResult:
        if task_type == "paper_summary":
            return run_paper_summary(request, context=context, broker=broker)
        if task_type == "experiment_extraction":
            return run_experiment_extraction(
                request,
                context=context,
                broker=broker,
                experiments=self.experiments,
            )
        if task_type == "paper_comparison":
            return run_paper_comparison(
                request,
                context=context,
                broker=broker,
                experiments=self.experiments,
                analyses=self.analyses,
            )
        if task_type == "data_analysis":
            if self.datasets is None:
                if request.method == SEPARATE_ANALYSIS and (
                    request.paper_ids or request.experiment_info_ids
                ):
                    # A paper-only separate analysis needs no dataset store; the
                    # handler reads task 3.6's experiment cards instead.
                    return run_data_analysis(
                        request,
                        context=context,
                        broker=broker,
                        datasets=None,
                        experiments=self.experiments,
                        store=self.analyses,
                    )
                raise TaskError(
                    TASK_HANDLER_UNAVAILABLE,
                    message="当前未接入数据表，数据分析任务无法开始；请先导入盒内数据。",
                    details={"box_id": context.box_id},
                )
            if request.method == COMPARABILITY_CHECK:
                return run_comparability_check(
                    request,
                    context=context,
                    broker=broker,
                    datasets=self.datasets,
                    experiments=self.experiments,
                    analyses=self.analyses,
                    store=self.analyses,
                    data_context=request.data_context,
                    conversions=request.unit_conversions,
                )
            return run_data_analysis(
                request,
                context=context,
                broker=broker,
                datasets=self.datasets,
                experiments=self.experiments,
                store=self.analyses,
            )
        if task_type == "box_qa":
            if self.answers is None:
                raise TaskError(
                    TASK_HANDLER_UNAVAILABLE,
                    message="问答服务未接入，本次没有生成回答。",
                    details={"box_id": context.box_id},
                )
            return run_box_qa(
                request,
                context=context,
                broker=broker,
                answers=self.answers,
                records=self.records,
            )
        raise TaskError(
            TASK_UNSUPPORTED_TASK_TYPE,
            details={"received": str(task_type)[:40]},
        )

    # --- refusal and persistence --------------------------------------------

    def _refused(
        self, request: TaskRequest, context: BoxContext, decision: RouteDecision
    ) -> TaskResult:
        """Rule 8: say what is missing, offer this box's candidates, do not execute."""

        undetermined = decision.task_type is None
        code = (
            decision.error_code
            or (TASK_TYPE_UNDETERMINED if undetermined else TASK_INPUT_REQUIRED)
        )
        needs = list(decision.needs_input) or [
            NeedsInput(
                field="task_type",
                prompt=INPUT_PROMPTS["task_type"],
                reason=",".join(decision.candidates) or "请求中没有可判定的任务类型",
                options=[
                    {"kind": "task_type", "value": item, "label": task_label(item)}
                    for item in TASK_TYPES
                ],
            )
        ]
        result = TaskResult.refused(
            task_type=decision.task_type,
            box_id=context.box_id,
            error=TaskError(
                code,
                retryable=False,
                details={
                    "box_id": context.box_id,
                    "missing": [item.field for item in needs],
                    "candidates": list(decision.candidates),
                    "rule": decision.rule,
                },
            ).error_info,
            needs_input=needs,
            request_id=request.request_id,
        )
        result.route = decision.to_dict()
        result.answer = render_needs_input(result)
        result.qa_id = self._save(result, request.question)
        return result

    def _save(
        self,
        result: TaskResult,
        question: str,
        *,
        parent_qa_id: str | None = None,
        sub_task_ids: Iterable[str] = (),
    ) -> str | None:
        if self.records is None:
            return None
        existing = (
            self.records.get(result.qa_id, box_id=result.box_id) if result.qa_id else None
        )
        if existing is not None:
            # box_qa already saved its own record through task 4.3's service; the task
            # layer only links it to the request that routed it, so one question keeps
            # exactly one record.
            existing.task_type = result.task_type
            existing.request_id = result.request_id
            existing.needs_input = [item.to_dict() for item in result.needs_input]
            existing.task_result = result.to_dict()
            existing.parent_qa_id = parent_qa_id or existing.parent_qa_id
            existing.sub_task_ids = list(sub_task_ids) or existing.sub_task_ids
            self.records.add(existing)
            return existing.id
        record = record_from_result(
            result,
            question=question,
            parent_qa_id=parent_qa_id,
            sub_task_ids=sub_task_ids,
            id=result.qa_id,
        )
        self.records.add(record)
        return record.id


def _as_error_info(exc: BaseException) -> ErrorInfo:
    info = getattr(exc, "error_info", None)
    if isinstance(info, ErrorInfo):
        return info
    return TaskError(TASK_HANDLER_FAILED, details={"reason": type(exc).__name__}).error_info


def _needs_input_for(error: ErrorInfo, task_type: str | None) -> list[NeedsInput]:
    """Turn a raised refusal into the same supplement form routing would show.

    The field comes from :data:`INPUT_FIELDS`, so the code — not the raise site —
    decides what the form asks for: `TASK_PAPER_NOT_IN_BOX` from routing and the same
    code from the citation gate both bind to `paper_ids`.
    """

    mapped = INPUT_FIELDS.get(error.code)
    fields = [mapped] if mapped else list((error.details or {}).get("missing") or ())
    return [
        NeedsInput(
            field=field,
            prompt=INPUT_PROMPTS.get(field, "请补充该任务所需的输入。"),
            reason=error.message,
            task_type=task_type,
        )
        for field in fields
    ]


def _plan_needs_input(steps: Sequence[TaskResult]) -> list[NeedsInput]:
    out: list[NeedsInput] = []
    for step in steps:
        for item in step.needs_input:
            if item.field not in {existing.field for existing in out}:
                out.append(item)
    return out


def _dedupe_citations(citations: Iterable[Any]) -> list[Any]:
    seen: dict[tuple[str, str], Any] = {}
    for citation in citations:
        seen.setdefault((citation.evidence_id, citation.quote), citation)
    return list(seen.values())


def render_plan_answer(result: TaskResult) -> str:
    lines = [f"本次请求拆分为 {len(result.sub_results)} 个子任务，按顺序处理："]
    for index, step in enumerate(result.sub_results, start=1):
        state = step.status.value
        head = f"{index}. {step.task_type}（{state}）"
        if step.needs_input:
            head += "：需要补充 " + "、".join(item.field for item in step.needs_input)
        elif step.error:
            head += "：" + step.error.message
        lines.append(head)
        if step.answer and not step.needs_input:
            lines.extend(f"   {line}" for line in step.answer.splitlines())
    return "\n".join(lines)


def render_needs_input(result: TaskResult) -> str:
    lines = [result.error.message if result.error else "还需要以下信息才能开始处理："]
    for item in result.needs_input:
        lines.append(f"- {item.field}：{item.prompt}")
        if item.reason:
            lines.append(f"  原因：{item.reason}")
        for option in item.options[:5]:
            label = option.get("label") or option.get("name") or option.get("value")
            if label:
                lines.append(f"  可选：{label}")
    return "\n".join(lines)
