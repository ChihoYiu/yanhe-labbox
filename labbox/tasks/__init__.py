"""Task 4.5 — 任务模式与路由 (one request, one routed and citable result).

Public surface for the UI layer:

    from labbox.tasks import TaskService, TaskRequest

    service = TaskService(papers=store, datasets=datasets, experiments=cards,
                          analyses=analyses, records=records)
    result = service.run(TaskRequest(box_id=box, question="对比两篇论文的吸附条件"))
    payload = result.to_envelope()          # contract section 10

`run` is the only entry point the screen needs: it resolves the box (task 4.1),
routes the request (rules 1-8), runs the handler behind an :class:`EvidenceBroker`
built from that box, and saves one `QARecord` per executed task. A mixed request
comes back as a ``task_plan`` whose ``sub_results`` keep their own inputs,
citations and errors; an under-specified one comes back ``failed`` with
``needs_input`` instead of a guessed answer, so the UI shows a form, not a retry.

The five task types are the contract's, and each result carries the structured
object its type promises — `PaperSummary`, `ExperimentInfo`, `PaperComparison`
with `comparison_dimensions`, `AnalysisResult`, or task 4.3's grounded answer —
never only free text.
"""

from __future__ import annotations

from .analysis import (
    ANALYSIS_TYPES,
    METHOD_LABELS,
    AnalysisResult,
    AnalysisStore,
    ChartSpec,
    VariableMapping,
    run_data_analysis,
)
from .boxqa import run_box_qa
from .charts import (
    OBSERVATION_CHART_TYPES,
    ChartOutcome,
    build_observation_charts,
)
from .comparability import (
    CHECK_STATUSES,
    DIMENSIONS,
    DIMENSION_LABELS,
    ComparisonCheck,
    build_comparability,
    check_comparability,
    run_comparability_check,
)
from .datasets import (
    COLUMN_ROLES,
    DATA_TYPES,
    DatasetError,
    DatasetStore,
    DatasetTable,
    read_csv,
)
from .errors import (
    FIT_ALIGNMENT_UNKNOWN,
    FIT_CONDITION_INCOMPATIBLE,
    FIT_CONFIRMATION_INCOMPLETE,
    FIT_CONFIRMATION_INVALID,
    FIT_CONFIRMATION_REQUIRED,
    FIT_CONFIRMATION_STALE,
    FIT_EXECUTION_FAILED,
    FIT_GROUP_TOO_SMALL,
    FIT_GROUPING_REQUIRED,
    FIT_METHOD_INCOMPATIBLE,
    FIT_MODEL_UNSUPPORTED,
    FIT_NO_RAW_OBSERVATIONS,
    FIT_PREFLIGHT_BLOCKED,
    FIT_PREFLIGHT_NOT_FOUND,
    FIT_SOURCE_IS_SUMMARY,
    FIT_UNIT_INCOMPATIBLE,
    FIT_UNIT_UNKNOWN,
    FIT_VARIABLE_MEANING_MISMATCH,
    FIT_VARIABLE_MISSING,
    INPUT_CODES,
    INPUT_FIELDS,
    INPUT_PROMPTS,
    TASK_ANALYSIS_PRECONDITION_FAILED,
    TASK_COLUMN_NOT_FOUND,
    TASK_DATASET_NOT_IN_BOX,
    TASK_HANDLER_FAILED,
    TASK_HANDLER_UNAVAILABLE,
    TASK_INPUT_REQUIRED,
    TASK_NEEDS_TWO_PAPERS,
    TASK_NO_DATASET_IN_BOX,
    TASK_NO_EVIDENCE,
    TASK_NO_PAPERS_IN_BOX,
    TASK_PAPER_NOT_IN_BOX,
    TASK_TYPE_UNDETERMINED,
    TASK_UNSUPPORTED_TASK_TYPE,
    TASK_VARIABLE_MAPPING_INCOMPLETE,
    TaskError,
    input_required,
    message_for_code,
)
from .evidence import EvidenceBroker
from .fit import (
    FIT_MODES,
    FIT_STATES,
    FitCheck,
    FitPreflight,
    FitSource,
    build_fit_preflight,
    confirm_fit,
    run_curve_fit,
)
from .models import (
    COMPARABILITY_STATUSES,
    TASK_TYPE_LABELS,
    TASK_TYPE_TO_ANSWER_TYPE,
    TASK_TYPES,
    NeedsInput,
    PaperComparison,
    PaperSummary,
    ComparisonDimension,
    ComparisonValue,
    RouteDecision,
    SubTask,
    TaskRequest,
    TaskResult,
    answer_type_for,
    overall_status,
    task_label,
)
from .paper_tasks import (
    build_comparison,
    render_comparison_answer,
    render_extraction_answer,
    render_summary_answer,
    run_experiment_extraction,
    run_paper_comparison,
    run_paper_summary,
)
from .qa import record_from_result
from .router import TaskWorkspace, classify, resolve_inputs, route, split_segments
from .separate import (
    SEPARATION_DIMENSIONS,
    SEPARATION_STATUSES,
    RequiredInformation,
    SeparateGroup,
    SeparateOutcome,
    SeparationReason,
    build_separate_analysis,
    run_separate_analysis,
)
from .service import TaskService

__all__ = [
    # orchestration
    "TaskService",
    "TaskWorkspace",
    "route",
    "classify",
    "split_segments",
    "resolve_inputs",
    "EvidenceBroker",
    "record_from_result",
    # request / result structures
    "TASK_TYPES",
    "TASK_TYPE_TO_ANSWER_TYPE",
    "TASK_TYPE_LABELS",
    "COMPARABILITY_STATUSES",
    "answer_type_for",
    "task_label",
    "TaskRequest",
    "TaskResult",
    "NeedsInput",
    "SubTask",
    "RouteDecision",
    "PaperSummary",
    "PaperComparison",
    "ComparisonDimension",
    "ComparisonValue",
    "overall_status",
    # handlers
    "run_paper_summary",
    "run_experiment_extraction",
    "run_paper_comparison",
    "run_data_analysis",
    "run_box_qa",
    "run_comparability_check",
    "build_comparability",
    "check_comparability",
    "build_observation_charts",
    "ChartOutcome",
    "OBSERVATION_CHART_TYPES",
    "ComparisonCheck",
    # task 5.5 fit gate
    "run_curve_fit",
    "confirm_fit",
    "build_fit_preflight",
    "FitPreflight",
    "FitCheck",
    "FitSource",
    "FIT_STATES",
    "FIT_MODES",
    # task 5.7 separate analysis
    "run_separate_analysis",
    "build_separate_analysis",
    "SeparateGroup",
    "SeparateOutcome",
    "SeparationReason",
    "RequiredInformation",
    "SEPARATION_DIMENSIONS",
    "SEPARATION_STATUSES",
    "CHECK_STATUSES",
    "DIMENSIONS",
    "DIMENSION_LABELS",
    "build_comparison",
    "render_summary_answer",
    "render_extraction_answer",
    "render_comparison_answer",
    # data layer
    "DatasetStore",
    "DatasetTable",
    "DatasetError",
    "read_csv",
    "DATA_TYPES",
    "COLUMN_ROLES",
    "AnalysisStore",
    "AnalysisResult",
    "ChartSpec",
    "VariableMapping",
    "ANALYSIS_TYPES",
    "METHOD_LABELS",
    # error contract
    "TaskError",
    "input_required",
    "message_for_code",
    "INPUT_CODES",
    "INPUT_FIELDS",
    "INPUT_PROMPTS",
    "TASK_UNSUPPORTED_TASK_TYPE",
    "TASK_TYPE_UNDETERMINED",
    "TASK_INPUT_REQUIRED",
    "TASK_PAPER_NOT_IN_BOX",
    "TASK_NO_PAPERS_IN_BOX",
    "TASK_NEEDS_TWO_PAPERS",
    "TASK_NO_EVIDENCE",
    "TASK_DATASET_NOT_IN_BOX",
    "TASK_NO_DATASET_IN_BOX",
    "TASK_VARIABLE_MAPPING_INCOMPLETE",
    "TASK_COLUMN_NOT_FOUND",
    "TASK_ANALYSIS_PRECONDITION_FAILED",
    "TASK_HANDLER_UNAVAILABLE",
    "TASK_HANDLER_FAILED",
    # task 5.5 fit errors
    "FIT_PREFLIGHT_BLOCKED",
    "FIT_NO_RAW_OBSERVATIONS",
    "FIT_SOURCE_IS_SUMMARY",
    "FIT_VARIABLE_MISSING",
    "FIT_VARIABLE_MEANING_MISMATCH",
    "FIT_MODEL_UNSUPPORTED",
    "FIT_UNIT_UNKNOWN",
    "FIT_UNIT_INCOMPATIBLE",
    "FIT_ALIGNMENT_UNKNOWN",
    "FIT_CONDITION_INCOMPATIBLE",
    "FIT_METHOD_INCOMPATIBLE",
    "FIT_GROUPING_REQUIRED",
    "FIT_GROUP_TOO_SMALL",
    "FIT_CONFIRMATION_REQUIRED",
    "FIT_CONFIRMATION_INVALID",
    "FIT_CONFIRMATION_INCOMPLETE",
    "FIT_CONFIRMATION_STALE",
    "FIT_PREFLIGHT_NOT_FOUND",
    "FIT_EXECUTION_FAILED",
]
