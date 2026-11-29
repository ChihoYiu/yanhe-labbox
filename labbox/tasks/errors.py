"""Stable task-mode error codes for task 4.5 (任务模式与路由).

Same rule as the parse / metadata / box-scope codes: `code` is what member A's UI
compiles its switches against, `message` is user-facing Chinese, and `details`
carries ids and counts only — never a server path or another box's content.

Two distinctions the UI has to be able to make, which is why a plain
`processing_status=failed` is not enough:

* `TASK_INPUT_REQUIRED` — the task was understood but a key input is missing.
  The result carries `needs_input` and the UI shows a form, not a retry button
  (`retryable=False`).
* every other code — something really did go wrong, so a retry or a re-index is
  the sensible next step.
"""

from __future__ import annotations

from typing import Any

from labbox.parsing.models import ErrorInfo

TASK_UNSUPPORTED_TASK_TYPE = "TASK_UNSUPPORTED_TASK_TYPE"
TASK_TYPE_UNDETERMINED = "TASK_TYPE_UNDETERMINED"
TASK_INPUT_REQUIRED = "TASK_INPUT_REQUIRED"
TASK_PAPER_NOT_IN_BOX = "TASK_PAPER_NOT_IN_BOX"
TASK_NO_PAPERS_IN_BOX = "TASK_NO_PAPERS_IN_BOX"
TASK_NEEDS_TWO_PAPERS = "TASK_NEEDS_TWO_PAPERS"
TASK_NO_EVIDENCE = "TASK_NO_EVIDENCE"
TASK_DATASET_NOT_IN_BOX = "TASK_DATASET_NOT_IN_BOX"
TASK_NO_DATASET_IN_BOX = "TASK_NO_DATASET_IN_BOX"
TASK_VARIABLE_MAPPING_INCOMPLETE = "TASK_VARIABLE_MAPPING_INCOMPLETE"
TASK_COLUMN_NOT_FOUND = "TASK_COLUMN_NOT_FOUND"
TASK_ANALYSIS_PRECONDITION_FAILED = "TASK_ANALYSIS_PRECONDITION_FAILED"
TASK_HANDLER_UNAVAILABLE = "TASK_HANDLER_UNAVAILABLE"
TASK_HANDLER_FAILED = "TASK_HANDLER_FAILED"

# Task 5.5 — fit gate. These are distinct from `TASK_ANALYSIS_PRECONDITION_FAILED`
# because the next step is a specific one: supply raw observations, choose a
# grouping, confirm a fingerprint, or re-run a stale preflight.
FIT_PREFLIGHT_BLOCKED = "FIT_PREFLIGHT_BLOCKED"
FIT_NO_RAW_OBSERVATIONS = "FIT_NO_RAW_OBSERVATIONS"
FIT_SOURCE_IS_SUMMARY = "FIT_SOURCE_IS_SUMMARY"
FIT_VARIABLE_MISSING = "FIT_VARIABLE_MISSING"
FIT_VARIABLE_MEANING_MISMATCH = "FIT_VARIABLE_MEANING_MISMATCH"
FIT_MODEL_UNSUPPORTED = "FIT_MODEL_UNSUPPORTED"
FIT_UNIT_UNKNOWN = "FIT_UNIT_UNKNOWN"
FIT_UNIT_INCOMPATIBLE = "FIT_UNIT_INCOMPATIBLE"
FIT_ALIGNMENT_UNKNOWN = "FIT_ALIGNMENT_UNKNOWN"
FIT_CONDITION_INCOMPATIBLE = "FIT_CONDITION_INCOMPATIBLE"
FIT_METHOD_INCOMPATIBLE = "FIT_METHOD_INCOMPATIBLE"
FIT_GROUPING_REQUIRED = "FIT_GROUPING_REQUIRED"
FIT_GROUP_TOO_SMALL = "FIT_GROUP_TOO_SMALL"
FIT_CONFIRMATION_REQUIRED = "FIT_CONFIRMATION_REQUIRED"
FIT_CONFIRMATION_INVALID = "FIT_CONFIRMATION_INVALID"
FIT_CONFIRMATION_INCOMPLETE = "FIT_CONFIRMATION_INCOMPLETE"
FIT_CONFIRMATION_STALE = "FIT_CONFIRMATION_STALE"
FIT_PREFLIGHT_NOT_FOUND = "FIT_PREFLIGHT_NOT_FOUND"
FIT_ALREADY_COMPLETED = "FIT_ALREADY_COMPLETED"
FIT_EXECUTION_FAILED = "FIT_EXECUTION_FAILED"

TASK_INPUT_REQUIRED_MESSAGE = "已识别任务类型，但缺少开始处理所需的资料，请在补充后重新提交。"

_DEFAULT_MESSAGES: dict[str, str] = {
    TASK_UNSUPPORTED_TASK_TYPE: "暂不支持该任务类型，请选择论文总结、实验条件提取、跨论文比较、数据分析或课题盒子问答。",
    TASK_TYPE_UNDETERMINED: "无法确定要执行哪一类任务，请补充说明，或直接选择任务类型。",
    TASK_INPUT_REQUIRED: TASK_INPUT_REQUIRED_MESSAGE,
    TASK_PAPER_NOT_IN_BOX: "当前课题盒子中没有这篇论文，任务未执行。",
    TASK_NO_PAPERS_IN_BOX: "当前课题盒子中还没有可处理的论文，请先导入或粘贴论文。",
    TASK_NEEDS_TWO_PAPERS: "跨论文比较至少需要两篇论文，请再选择一篇。",
    TASK_NO_EVIDENCE: "盒子资料中没有找到可以支撑结论的原文片段，本次未生成引用。",
    TASK_DATASET_NOT_IN_BOX: "当前课题盒子中没有这个数据集，分析未执行。",
    TASK_NO_DATASET_IN_BOX: "当前课题盒子中还没有数据集，请上传 CSV 后再发起分析。",
    TASK_VARIABLE_MAPPING_INCOMPLETE: "分析所需的变量映射（自变量、因变量或分组列）不完整，请在字段列表中确认后重试。",
    TASK_COLUMN_NOT_FOUND: "数据集中找不到请求的列，请核对列名后重试。",
    TASK_ANALYSIS_PRECONDITION_FAILED: "数据量、数据类型或单位条件不满足，本次未输出统计或拟合结果。",
    TASK_HANDLER_UNAVAILABLE: "该任务类型的处理器尚不可用，请求未执行。",
    TASK_HANDLER_FAILED: "任务处理未完成，本次没有生成可引用的结果，请稍后重试。",
    FIT_PREFLIGHT_BLOCKED: "拟合预检查未通过，本次没有调用拟合代码；请按阻断原因补充数据或改为分开分析。",
    FIT_NO_RAW_OBSERVATIONS: "拟合需要原始观测点，当前资料只有汇总值或已发表的拟合参数，不能重新拟合。",
    FIT_SOURCE_IS_SUMMARY: "论文报告的是拟合参数或汇总统计，没有模型所需的原始观测点，不能作为拟合输入。",
    FIT_VARIABLE_MISSING: "拟合至少需要明确的自变量和因变量，当前变量映射不完整。",
    FIT_VARIABLE_MEANING_MISMATCH: "自变量或因变量的含义不同，不能作为同一个拟合变量合并。",
    FIT_MODEL_UNSUPPORTED: "当前只实现了线性最小二乘拟合，请求的模型尚未接入。",
    FIT_UNIT_UNKNOWN: "自变量或因变量缺少可识别的单位，无法确认数值含义。",
    FIT_UNIT_INCOMPATIBLE: "两侧单位无法按受控规则换算，数值不能合并拟合。",
    FIT_ALIGNMENT_UNKNOWN: "拟合变量来自多个数据集，但未确认行对齐方式。",
    FIT_CONDITION_INCOMPATIBLE: "关键实验条件不一致，且没有可执行的分组方案，不能合并拟合。",
    FIT_METHOD_INCOMPATIBLE: "测量方法存在实质差异，没有等效依据，不能合并拟合。",
    FIT_GROUPING_REQUIRED: "数据中存在变化的实验条件，需要先选择分组方案或改为分别拟合。",
    FIT_GROUP_TOO_SMALL: "某个分组内的有效观测点不足，无法单独拟合。",
    FIT_CONFIRMATION_REQUIRED: "拟合尚未获得有效确认：请提交预检查的指纹与待确认项，而不是只传 confirmed=true。",
    FIT_CONFIRMATION_INVALID: "拟合确认与当前预检查不匹配，请重新打开预检查后确认。",
    FIT_CONFIRMATION_INCOMPLETE: "拟合确认未覆盖全部待确认项，请逐项确认模型、映射、单位、分组或拟合范围。",
    FIT_CONFIRMATION_STALE: "确认所绑定的数据、映射或拟合配置已变化，旧确认失效；请查看新的预检查后重新确认。",
    FIT_PREFLIGHT_NOT_FOUND: "当前课题盒子中没有这次拟合预检查记录，无法确认。",
    FIT_ALREADY_COMPLETED: "该拟合已经执行完成，无需再次确认。",
    FIT_EXECUTION_FAILED: "拟合执行失败，本次没有生成可用结果，请检查数据后重试。",
}

# Which input the user has to supply for each refusal. Kept next to the codes
# because the pairing is a contract with member A's form, not a detail of whichever
# handler happened to raise: `TASK_PAPER_NOT_IN_BOX` from routing and the same code
# from a citation check must both bind to `paper_ids`.
INPUT_FIELDS: dict[str, str] = {
    TASK_PAPER_NOT_IN_BOX: "paper_ids",
    TASK_NO_PAPERS_IN_BOX: "paper_ids",
    TASK_NEEDS_TWO_PAPERS: "paper_ids",
    TASK_NO_EVIDENCE: "paper_ids",
    TASK_DATASET_NOT_IN_BOX: "dataset_ids",
    TASK_NO_DATASET_IN_BOX: "dataset_ids",
    TASK_COLUMN_NOT_FOUND: "variable_mappings",
    TASK_VARIABLE_MAPPING_INCOMPLETE: "variable_mappings",
    TASK_ANALYSIS_PRECONDITION_FAILED: "variable_mappings",
    FIT_PREFLIGHT_BLOCKED: "fit_data",
    FIT_NO_RAW_OBSERVATIONS: "dataset_ids",
    FIT_SOURCE_IS_SUMMARY: "dataset_ids",
    FIT_VARIABLE_MISSING: "variable_mappings",
    FIT_VARIABLE_MEANING_MISMATCH: "variable_mappings",
    FIT_MODEL_UNSUPPORTED: "fit_options.model",
    FIT_UNIT_UNKNOWN: "variable_mappings",
    FIT_UNIT_INCOMPATIBLE: "variable_mappings",
    FIT_ALIGNMENT_UNKNOWN: "fit_options.align_by",
    FIT_CONDITION_INCOMPATIBLE: "fit_options.group_by",
    FIT_METHOD_INCOMPATIBLE: "fit_options.group_by",
    FIT_GROUPING_REQUIRED: "fit_options.group_by",
    FIT_GROUP_TOO_SMALL: "fit_options.group_by",
    FIT_CONFIRMATION_REQUIRED: "fit_confirmation",
    FIT_CONFIRMATION_INVALID: "fit_confirmation",
    FIT_CONFIRMATION_INCOMPLETE: "fit_confirmation",
    FIT_CONFIRMATION_STALE: "fit_confirmation",
    FIT_PREFLIGHT_NOT_FOUND: "analysis_id",
    FIT_ALREADY_COMPLETED: "analysis_id",
}

# Chinese prompts for the same fields, so a form asks the same question wherever the
# refusal came from.
INPUT_PROMPTS: dict[str, str] = {
    "task_type": "请选择要执行的任务类型：论文总结、实验条件提取、跨论文比较、数据分析或课题盒子问答。",
    "question": "请把问题说得更具体一些，或指明要处理的论文。",
    "paper_ids": "要处理哪几篇论文？",
    "dataset_ids": "要分析哪一份数据？",
    "variable_mappings": "请指定各变量对应的数据列。",
    "fit_data": "请补充原始观测数据，或选择按条件分组／分开分析。",
    "fit_options.model": "请选择已支持的拟合模型（当前为线性最小二乘）。",
    "fit_options.align_by": "多个数据集配对时需要指定行对齐列。",
    "fit_options.group_by": "请选择用于分组的列，或改为分开拟合。",
    "fit_confirmation": "请确认预检查中的模型、变量映射、单位换算、分组方案和拟合范围。",
    "analysis_id": "请提供要确认的拟合预检查记录。",
}

# "Go and supply something" codes: the UI renders `needs_input` instead of a retry.
INPUT_CODES = frozenset(
    {
        TASK_TYPE_UNDETERMINED,
        TASK_INPUT_REQUIRED,
        TASK_NEEDS_TWO_PAPERS,
        TASK_VARIABLE_MAPPING_INCOMPLETE,
        TASK_COLUMN_NOT_FOUND,
        TASK_ANALYSIS_PRECONDITION_FAILED,
        FIT_PREFLIGHT_BLOCKED,
        FIT_NO_RAW_OBSERVATIONS,
        FIT_SOURCE_IS_SUMMARY,
        FIT_VARIABLE_MISSING,
        FIT_VARIABLE_MEANING_MISMATCH,
        FIT_MODEL_UNSUPPORTED,
        FIT_UNIT_UNKNOWN,
        FIT_UNIT_INCOMPATIBLE,
        FIT_ALIGNMENT_UNKNOWN,
        FIT_CONDITION_INCOMPATIBLE,
        FIT_METHOD_INCOMPATIBLE,
        FIT_GROUPING_REQUIRED,
        FIT_GROUP_TOO_SMALL,
        FIT_CONFIRMATION_REQUIRED,
        FIT_CONFIRMATION_INVALID,
        FIT_CONFIRMATION_INCOMPLETE,
        FIT_CONFIRMATION_STALE,
        FIT_PREFLIGHT_NOT_FOUND,
        FIT_ALREADY_COMPLETED,
    }
)


class TaskError(Exception):
    """Raised when a task cannot be started or completed as requested.

    `ParseError`-shaped (`code` / `message` / `details` / `retryable` plus
    `.error_info`) so the contract section 10 envelope wraps it unchanged and the
    service can turn any raise site into a `failed` result without inventing a
    second error channel.
    """

    def __init__(
        self,
        code: str,
        *,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.code = code
        self.message = message or _DEFAULT_MESSAGES.get(code, "任务未能完成，请检查输入后重试。")
        self.details = details
        self.retryable = code not in INPUT_CODES if retryable is None else retryable
        super().__init__(self.message)

    @property
    def error_info(self) -> ErrorInfo:
        return ErrorInfo(
            code=self.code,
            message=self.message,
            details=self.details,
            retryable=self.retryable,
        )

    @property
    def asks_for_input(self) -> bool:
        """True when the user — not the pipeline — has to act next."""

        return self.code in INPUT_CODES

    def to_dict(self) -> dict[str, Any]:
        return self.error_info.to_dict()


def input_required(
    code: str,
    needs_input: list[Any],
    *,
    message: str | None = None,
    details: dict[str, Any] | None = None,
) -> TaskError:
    """The refusal used whenever a task is understood but under-specified.

    `details.missing` lists the field names so a caller can switch on them without
    parsing the Chinese message; the structured prompts live in `needs_input`.
    """

    merged = dict(details or {})
    merged["missing"] = [item.field for item in needs_input]
    return TaskError(
        code,
        message=message,
        details=merged,
        retryable=False,
    )


def message_for_code(code: str) -> str:
    return _DEFAULT_MESSAGES.get(code, "任务未能完成，请检查输入后重试。")
