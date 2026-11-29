"""Task routing: what kind of work was asked for, and may it start (task 4.5).

The router is a *classifier plus gatekeeper*, not an executor:

* rules 2-6 map the request to a task type — explicit UI selection first (rule 1),
  then the strongest signal in the text, ordered so an explicit CSV/statistics/fitting
  request beats a bare mention of 比较, which is what rule 2 asks for;
* rule 7 splits a multi-task request into an ordered plan whose entries keep their own
  inputs, results and citations;
* rule 8 stops instead of guessing. Every task type declares the material it cannot
  work without — the papers to summarise, the two papers to compare, the dataset plus
  the variable mapping to analyse — and an unresolved one becomes a
  :class:`~labbox.tasks.models.NeedsInput` entry carrying the concrete candidates from
  this box, not a hallucinated default.

Resolution only ever looks inside the requested box: papers come from
``PaperStore.papers(box_id)``, datasets from ``DatasetStore.list(box_id)``, and the
relevance ranking is task 4.2's ``retrieve()`` — the same box-scoped, provenance-
verified pipeline the search screen uses, so routing cannot pick a paper the search
layer would not have returned.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from labbox.parsing.models import Paper
from labbox.parsing.store import PaperStore
from labbox.retrieval import retrieve

from .analysis import (
    COMPARABILITY_CHECK,
    CURVE_FIT,
    GROUP_COMPARISON,
    METHOD_LABELS,
    SEPARATE_ANALYSIS,
    SUMMARY,
)
from .datasets import DatasetStore, find_column
from .errors import (
    TASK_COLUMN_NOT_FOUND,
    TASK_DATASET_NOT_IN_BOX,
    TASK_PAPER_NOT_IN_BOX,
    TASK_UNSUPPORTED_TASK_TYPE,
)
from .models import TASK_TYPES, NeedsInput, RouteDecision, SubTask, TaskRequest, task_label

# Rule order from the task brief: data analysis wins over comparison, which wins over
# extraction, which wins over summary; `box_qa` is the general-material fallback. It
# only breaks ties between equally strong signals, so a real summary request is never
# outranked by an incidental 什么.
RULE_PRIORITY = (
    "data_analysis",
    "paper_comparison",
    "experiment_extraction",
    "paper_summary",
    "box_qa",
)

# A segment with no signal at all continues the previous task's wording ("比较一下，
# 看哪个更稳"), it is not its own task.
_SEGMENT_BOUNDARIES = re.compile(
    r"[。；;\n]+|(?:然后|接着|另外|此外|最后|顺便|再帮我|再给我|帮我再)"
)

_SIGNALS: tuple[tuple[str, int, str], ...] = (
    # --- rule 2: CSV / statistics / fitting -------------------------------
    ("data_analysis", 5, r"csv|数据表|数据集|我的数据|上传的数据|\bdata ?set\b|\bspreadsheet\b"),
    ("data_analysis", 4, r"分开分析|分别分析|分开拟合|分别拟合|不可比|各组分别|不要合并|不能合并"),
    ("data_analysis", 3, r"统计|拟合|回归|标准差|方差|显著性|p ?值|均值|相关系数|线性关系|散点|做图|画(?:个|一张)?图|\br[²2]\b"),
    ("data_analysis", 1, r"分析"),
    # --- rule 3: comparing papers ----------------------------------------
    ("paper_comparison", 4, r"(论文|文献|篇)[^。，,]{0,12}(比较|对比|差异|不同|哪个|谁|优劣)"),
    ("paper_comparison", 4, r"(比较|对比|相比)[^。，,]{0,12}(论文|文献|篇|它们|两者|两篇|几篇|各自)"),
    ("paper_comparison", 4, r"两篇|多篇|几篇|不同论文|这些论文|\bvs\.?\b"),
    ("paper_comparison", 2, r"比较|对比|哪个更|优劣"),
    # --- rule 4: experiment fields ---------------------------------------
    ("experiment_extraction", 4, r"(提取|抽取|整理出|列出|识别)[^。，,]{0,10}(实验|条件|参数|材料|试剂|方法|变量|步骤|流程|设备)"),
    ("experiment_extraction", 4, r"实验(条件|参数|变量|步骤|流程|设计)|反应条件|实验材料清单|方法学"),
    ("experiment_extraction", 3, r"(材料|试剂|设备|变量|条件|参数|步骤)(清单|列表|分别是什么)"),
    ("experiment_extraction", 2, r"提取|抽取"),
    # --- rule 5: summarising ---------------------------------------------
    ("paper_summary", 4, r"总结|概括|汇总|归纳|摘出|摘要|综述|\bsummar(?:ize|y)\b|\boverview\b"),
    ("paper_summary", 3, r"讲了什么|研究了什么|主要发现|核心结论|研究问题是什么|创新点|贡献"),
    ("paper_summary", 2, r"结论|发现|要点"),
    # --- rule 6: general material question --------------------------------
    ("box_qa", 1, r"[?？]\s*$|什么|如何|怎样|为什么|是否|多少|哪些|哪个|\b(what|when|where|why|how|which)\b"),
)

_COMPILED = [
    (task_type, weight, re.compile(pattern, re.IGNORECASE))
    for task_type, weight, pattern in _SIGNALS
]

_FIT_TERMS = re.compile(r"拟合|回归|线性|斜率|\bslope\b|\bfit\b|校准曲线|标准曲线")
_COMPARE_TERMS = re.compile(r"比较|差异|显著|更高|更低|影响|两组|不同(?:水平|条件|组)|两成")
_SEPARATE_TERMS = re.compile(
    r"分开分析|分别分析|分开拟合|分别拟合|不可比|分组分别|各组分别|各自分析|不要合并|不能合并"
)
_ALL_PAPERS_TERMS = re.compile(r"所有论文|全部论文|每篇|这几篇|盒子里的论文|整个盒子")
_ORDINAL_RE = re.compile(r"第\s*([一二三四五六七八九十1-9])\s*(?:篇|个|份|条)")
_ORDINALS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

# A search hit only nominates a paper when it clearly beats the runner-up. Relevance
# is task 4.2's 0-1 ranking score, not a probability.
_RELEVANCE_MARGIN = 1.25
_MIN_RELEVANCE = 0.3
_RETRIEVAL_LIMIT = 12
_MAX_AUTO_SUMMARY_PAPERS = 3

_REQUIRED_MAPPINGS = {
    CURVE_FIT: ("x", "y"),
    GROUP_COMPARISON: ("group", "value"),
    # Separate analysis may be a single dataset with one value column, a dataset
    # split by a group column, or papers only. A group column is optional; the
    # handler reports rows without a group label as their own unconfirmed group.
    SEPARATE_ANALYSIS: ("value",),
    SUMMARY: ("value",),
    COMPARABILITY_CHECK: ("value",),
}


@dataclass
class TaskWorkspace:
    """What the box currently holds, as far as routing is allowed to look.

    ``registry`` is task 4.1's ``BoxRegistry``: when one is supplied the retrieval
    call checks membership and access before it ranks anything, so routing asks the
    same question the search screen asks rather than a weaker one.
    """

    papers: PaperStore
    datasets: DatasetStore | None = None
    experiments: Any = None
    registry: Any = None


@dataclass
class ResolvedInputs:
    """One sub-task's inputs after resolution, plus what is still missing.

    ``error_code`` lets a refusal keep its specific meaning: a paper id the box cannot
    see is ``TASK_PAPER_NOT_IN_BOX`` (isolation), not a vague "please choose a paper".
    """

    paper_ids: list[str] = field(default_factory=list)
    dataset_ids: list[str] = field(default_factory=list)
    mappings: list[dict[str, Any]] = field(default_factory=list)
    method: str | None = None
    needs_input: list[NeedsInput] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None

    @property
    def ready(self) -> bool:
        return not self.needs_input


def classify(text: str) -> list[tuple[str, float, list[str]]]:
    """Rank the task types one piece of text suggests, strongest first.

    Scores are summed per task type, so two weak data signals outrank one bare 总结,
    and the matched terms come back too — a routing decision has to be explainable in
    the demo output rather than delivered as an unlabelled class id.
    """

    haystack = text or ""
    scores: dict[str, float] = {}
    terms: dict[str, list[str]] = {}
    for task_type, weight, pattern in _COMPILED:
        match = pattern.search(haystack)
        if not match:
            continue
        scores[task_type] = scores.get(task_type, 0.0) + weight
        terms.setdefault(task_type, []).append(match.group(0))
    if not scores:
        return []
    ranked = sorted(scores.items(), key=lambda item: (-item[1], RULE_PRIORITY.index(item[0])))
    highest = ranked[0][1]
    return [
        (task_type, score / highest, terms.get(task_type, []))
        for task_type, score in ranked
        if score > 0
    ]


def split_segments(question: str) -> list[str]:
    parts = [part.strip(" ，,、") for part in _SEGMENT_BOUNDARIES.split(question or "")]
    return [part for part in parts if part]


def route(
    request: TaskRequest,
    workspace: TaskWorkspace,
    *,
    box_id: str | None = None,
) -> RouteDecision:
    """Decide the task type(s) and check that each one can actually start.

    An explicit ``request.task_type`` wins over the wording even when they disagree
    (rule 1: the selection *is* the user's statement of intent), but the required
    material is validated either way.
    """

    scope = box_id or request.box_id
    text = request.question or ""

    if request.task_type is not None:
        if request.task_type not in TASK_TYPES:
            return _unsupported(request.task_type)
        return _decision_for(
            request.task_type,
            request,
            workspace,
            scope,
            rule="explicit_selection",
            confidence=1.0,
            terms=[],
        )

    plans = _plan_segments(text, request)
    if plans is None:
        return _ambiguous(text)
    if not plans:
        return _undetermined(request)

    if len(plans) == 1:
        task_type, segments, terms = plans[0]
        return _decision_for(
            task_type,
            _child_request(request, scope, task_type, segments),
            workspace,
            scope,
            rule="inferred",
            confidence=1.0,
            terms=terms,
        )

    decision = RouteDecision(task_type=plans[0][0], rule="multi_task_plan", confidence=1.0)
    for order, (task_type, segments, terms) in enumerate(plans):
        child = _decision_for(
            task_type,
            _child_request(request, scope, task_type, segments),
            workspace,
            scope,
            rule="multi_task_plan",
            confidence=1.0,
            terms=terms,
        )
        sub_task = child.sub_tasks[0]
        sub_task.order = order
        decision.sub_tasks.append(sub_task)
        decision.needs_input.extend(child.needs_input)
        decision.warnings.extend(child.warnings)
        decision.matched_terms.extend(terms)
    return decision


def _plan_segments(
    text: str, request: TaskRequest
) -> list[tuple[str, list[str], list[str]]] | None:
    """Split a request into ordered ``(task_type, segments, terms)`` steps.

    ``None`` means the wording is genuinely ambiguous — two task types fit one segment
    equally well — and the caller turns that into a question.
    """

    segments = split_segments(text) or [text]
    plans: list[list[Any]] = []
    for segment in segments:
        ranked = classify(segment)
        if not ranked:
            if plans:
                plans[-1][1].append(segment)
            continue
        task_type, _, terms = ranked[0]
        if len(ranked) > 1 and ranked[1][1] >= 0.99 and task_type != "box_qa":
            return None
        existing = next((item for item in plans if item[0] == task_type), None)
        if existing is not None:
            existing[1].append(segment)
            existing[2].extend(terms)
        else:
            plans.append([task_type, [segment], list(terms)])
    return [(item[0], item[1], item[2]) for item in plans]


def _child_request(
    request: TaskRequest, scope: str, task_type: str, segments: Sequence[str]
) -> TaskRequest:
    return TaskRequest(
        box_id=scope,
        question=request.question,
        task_type=task_type,
        paper_ids=list(request.paper_ids),
        dataset_ids=list(request.dataset_ids),
        experiment_info_ids=list(request.experiment_info_ids),
        variable_mappings=list(request.variable_mappings),
        method=request.method,
        data_context=dict(request.data_context) if request.data_context else None,
        unit_conversions=[
            dict(item) for item in request.unit_conversions if isinstance(item, dict)
        ],
        fit_options=dict(request.fit_options),
        analysis_id=request.analysis_id,
        fit_confirmation=(
            dict(request.fit_confirmation) if request.fit_confirmation else None
        ),
        user_id=request.user_id,
        request_id=request.request_id,
        segment="；".join(segments),
    )


def _decision_for(
    task_type: str,
    request: TaskRequest,
    workspace: TaskWorkspace,
    box_id: str,
    *,
    rule: str,
    confidence: float,
    terms: Sequence[str],
) -> RouteDecision:
    resolved = resolve_inputs(task_type, request, workspace, box_id)
    decision = RouteDecision(
        task_type=task_type,
        rule=rule,
        confidence=confidence,
        matched_terms=list(dict.fromkeys(terms)),
        needs_input=resolved.needs_input,
        warnings=resolved.warnings,
        error_code=resolved.error_code,
    )
    decision.sub_tasks = [
        SubTask(
            task_type=task_type,
            order=0,
            request=TaskRequest(
                box_id=box_id,
                question=request.question,
                task_type=task_type,
                paper_ids=(
                    resolved.paper_ids
                    or (
                        list(request.paper_ids)
                        if task_type == "data_analysis"
                        and (
                            request.method
                            in (COMPARABILITY_CHECK, CURVE_FIT, SEPARATE_ANALYSIS)
                            or resolved.method
                            in (COMPARABILITY_CHECK, CURVE_FIT, SEPARATE_ANALYSIS)
                        )
                        else []
                    )
                ),
                dataset_ids=resolved.dataset_ids,
                experiment_info_ids=list(request.experiment_info_ids),
                variable_mappings=resolved.mappings,
                method=resolved.method,
                data_context=(
                    dict(request.data_context) if request.data_context else None
                ),
                unit_conversions=[
                    dict(item)
                    for item in request.unit_conversions
                    if isinstance(item, dict)
                ],
                fit_options=dict(request.fit_options),
                analysis_id=request.analysis_id,
                fit_confirmation=(
                    dict(request.fit_confirmation) if request.fit_confirmation else None
                ),
                user_id=request.user_id,
                request_id=request.request_id,
                segment=request.segment or request.question,
            ),
        )
    ]
    return decision


def _unsupported(task_type: str) -> RouteDecision:
    return RouteDecision(
        task_type=None,
        rule="explicit_selection_unknown",
        candidates=[task_type],
        error_code=TASK_UNSUPPORTED_TASK_TYPE,
        needs_input=[
            NeedsInput(
                field="task_type",
                prompt="请选择支持的任务类型。",
                reason=f"暂不支持的任务类型：{task_type}",
                options=[
                    {"kind": "task_type", "value": item, "label": task_label(item)}
                    for item in TASK_TYPES
                ],
            )
        ],
    )


def _ambiguous(text: str) -> RouteDecision:
    ranked = classify(text)
    tied = [item[0] for item in ranked if item[1] >= 0.99][:3]
    return RouteDecision(
        task_type=None,
        rule="ambiguous_signals",
        confidence=1.0,
        candidates=tied,
        matched_terms=[term for _, _, terms in ranked for term in terms][:6],
        needs_input=[
            NeedsInput(
                field="task_type",
                prompt="这句话可以有多种理解，请选择要执行的任务类型。",
                reason="多种任务类型的匹配度相同，未擅自选择",
                options=[
                    {"kind": "task_type", "value": item, "label": task_label(item)}
                    for item in tied
                ],
            )
        ],
    )


def _undetermined(request: TaskRequest) -> RouteDecision:
    return RouteDecision(
        task_type=None,
        rule="no_signal",
        needs_input=[
            NeedsInput(
                field="task_type",
                prompt="还不确定要我做什么，请补充一句说明，或直接选择任务类型。",
                reason="请求中没有可识别的任务意图",
                options=[
                    {"kind": "task_type", "value": item, "label": task_label(item)}
                    for item in TASK_TYPES
                ],
            )
        ],
    )


# --- input resolution (rule 1: validate the material a task needs) -----------


def resolve_inputs(
    task_type: str,
    request: TaskRequest,
    workspace: TaskWorkspace,
    box_id: str,
) -> ResolvedInputs:
    if task_type == "paper_summary":
        return _resolve_summary_inputs(request, workspace, box_id)
    if task_type == "experiment_extraction":
        return _resolve_extraction_inputs(request, workspace, box_id)
    if task_type == "paper_comparison":
        return _resolve_comparison_inputs(request, workspace, box_id)
    if task_type == "data_analysis":
        return resolve_data_inputs(request, workspace, box_id)
    return _resolve_box_qa_inputs(request, workspace, box_id)


def _resolve_summary_inputs(
    request: TaskRequest, workspace: TaskWorkspace, box_id: str
) -> ResolvedInputs:
    """Summary may run on 指定论文 or on the box's 相关论文 (brief: 论文总结)."""

    papers = _papers(workspace, box_id)
    if not papers:
        return ResolvedInputs(needs_input=[_no_papers("paper_summary")])
    specified = _specified(request, papers)
    if specified is None:
        return _invisible_papers(request, "paper_summary")
    if specified:
        return ResolvedInputs(paper_ids=specified)
    if len(papers) == 1:
        return ResolvedInputs(
            paper_ids=[papers[0].id],
            warnings=["请求未指定论文，已对盒子中唯一一篇论文进行总结。"],
        )
    ranked = _rank_papers(
        workspace, box_id, request.segment or request.question, user_id=request.user_id
    )
    if ranked:
        chosen = [item.id for item in ranked[:_MAX_AUTO_SUMMARY_PAPERS]]
        return ResolvedInputs(
            paper_ids=chosen,
            warnings=[f"请求未指定论文，已按盒子内检索相关度选出 {len(chosen)} 篇相关论文。"],
        )
    return ResolvedInputs(
        needs_input=[
            NeedsInput(
                field="paper_ids",
                prompt="要总结哪一篇论文？",
                reason="盒子中有多篇论文，且问题没有指向具体某篇",
                task_type="paper_summary",
                options=_paper_options(papers),
            )
        ]
    )


def _resolve_extraction_inputs(
    request: TaskRequest, workspace: TaskWorkspace, box_id: str
) -> ResolvedInputs:
    papers = _papers(workspace, box_id)
    if not papers:
        return ResolvedInputs(needs_input=[_no_papers("experiment_extraction")])
    specified = _specified(request, papers)
    if specified is None:
        return _invisible_papers(request, "experiment_extraction")
    if specified:
        return ResolvedInputs(paper_ids=specified)
    if len(papers) == 1:
        return ResolvedInputs(paper_ids=[papers[0].id])
    return ResolvedInputs(
        needs_input=[
            NeedsInput(
                field="paper_ids",
                prompt="要从哪一篇（或哪几篇）论文提取实验条件？",
                reason="提取必须指名论文，盒子中有多篇候选",
                task_type="experiment_extraction",
                options=_paper_options(papers),
            )
        ]
    )


def _resolve_comparison_inputs(
    request: TaskRequest, workspace: TaskWorkspace, box_id: str
) -> ResolvedInputs:
    papers = _papers(workspace, box_id)
    if len(papers) < 2:
        return ResolvedInputs(
            needs_input=[
                NeedsInput(
                    field="paper_ids",
                    prompt=f"跨论文比较至少需要两篇论文，当前盒子只有 {len(papers)} 篇，请再导入一篇。",
                    reason="盒子内论文不足两篇",
                    task_type="paper_comparison",
                    options=_paper_options(papers),
                )
            ]
        )
    specified = _specified(request, papers)
    if specified is None:
        return _invisible_papers(request, "paper_comparison")
    if len(specified) >= 2:
        return ResolvedInputs(paper_ids=specified)
    text = request.segment or request.question or ""
    if _ALL_PAPERS_TERMS.search(text):
        return ResolvedInputs(
            paper_ids=[paper.id for paper in papers],
            warnings=["请求未逐篇指名，已比较盒子内全部论文。"],
        )
    if len(papers) == 2 and not specified:
        return ResolvedInputs(paper_ids=[paper.id for paper in papers])
    return ResolvedInputs(
        paper_ids=specified,
        needs_input=[
            NeedsInput(
                field="paper_ids",
                prompt="还要和哪一篇（或哪几篇）比较？"
                if specified
                else "要比较哪几篇论文？",
                reason="跨论文比较需要至少两篇被指名的论文",
                task_type="paper_comparison",
                options=_paper_options(
                    [paper for paper in papers if paper.id not in specified]
                ),
            )
        ],
    )


def _resolve_box_qa_inputs(
    request: TaskRequest, workspace: TaskWorkspace, box_id: str
) -> ResolvedInputs:
    resolved = ResolvedInputs()
    if not (request.question or "").strip():
        resolved.needs_input.append(
            NeedsInput(
                field="question",
                prompt="请输入要提问的内容。",
                reason="问题为空",
                task_type="box_qa",
            )
        )
        return resolved
    papers = _papers(workspace, box_id)
    has_data = bool(workspace.datasets and workspace.datasets.list(box_id))
    if not papers and not has_data:
        resolved.needs_input.append(_no_papers("box_qa"))
    return resolved


def resolve_data_inputs(
    request: TaskRequest, workspace: TaskWorkspace, box_id: str
) -> ResolvedInputs:
    """Dataset + variable mapping preconditions for ``data_analysis``.

    A missing or ambiguous mapping becomes a question, never a guess: fitting a slope
    across ``mg/L`` and ``µg/mL`` because two column names looked similar is precisely
    the speculative result the task brief forbids.
    """

    resolved = ResolvedInputs()
    inferred_method = request.method or infer_method(request.segment or request.question)
    if (
        inferred_method == CURVE_FIT
        and not request.dataset_ids
        and (request.paper_ids or request.experiment_info_ids)
    ):
        # A fit request that names only papers still reaches the fit preflight:
        # the handler has to refuse it for having no raw observations, rather than
        # the router pretending the task type was never understood.
        return ResolvedInputs(
            paper_ids=list(request.paper_ids),
            method=CURVE_FIT,
            warnings=[
                "拟合请求没有数据集；交由拟合预检查判定是否存在原始观测点。"
            ],
        )
    store = workspace.datasets
    if (
        inferred_method == SEPARATE_ANALYSIS
        and not request.dataset_ids
        and (request.paper_ids or request.experiment_info_ids)
    ):
        # Paper-only separate analysis: a paper card's reported values are a usable
        # summary group even when the box has no CSV (or no dataset store at all).
        # The handler still verifies the papers belong to this box.
        return ResolvedInputs(
            paper_ids=list(dict.fromkeys(request.paper_ids)),
            method=SEPARATE_ANALYSIS,
            warnings=[
                "分开分析请求没有数据集，将只按论文实验记录生成各自摘要。"
            ],
        )
    if store is None:
        resolved.needs_input.append(
            NeedsInput(
                field="dataset_ids",
                prompt="当前没有可用的数据集来源，请先上传 CSV 数据集。",
                reason="没有接入数据集存储",
                task_type="data_analysis",
            )
        )
        return resolved

    for dataset_id in request.dataset_ids:
        if store.get(dataset_id, box_id) is None:
            resolved.needs_input.append(
                NeedsInput(
                    field="dataset_ids",
                    prompt="请求的数据集不在当前课题盒子中，请重新选择。",
                    reason="数据集不属于该盒子或尚未上传",
                    task_type="data_analysis",
                    options=[
                        {"kind": "dataset", "dataset_id": item.id, "label": item.name}
                        for item in store.list(box_id)
                    ],
                )
            )
            resolved.error_code = TASK_DATASET_NOT_IN_BOX
            return resolved

    datasets = store.list(box_id)
    if not datasets:
        resolved.needs_input.append(
            NeedsInput(
                field="dataset_ids",
                prompt="这个课题盒子里还没有数据集，请先上传 CSV 再发起分析。",
                reason="盒子内没有数据集",
                task_type="data_analysis",
            )
        )
        return resolved

    chosen = [str(item) for item in request.dataset_ids]
    if not chosen:
        text = _normalize(request.segment or request.question)
        named = [item.id for item in datasets if _normalize(item.name) and _normalize(item.name) in text]
        if len(named) == 1:
            chosen = named
        elif len(datasets) == 1:
            chosen = [datasets[0].id]
            resolved.warnings.append("请求未指名数据集，已选用盒子中唯一的数据集。")
    if not chosen:
        resolved.needs_input.append(
            NeedsInput(
                field="dataset_ids",
                prompt="要分析哪个数据集？",
                reason="盒子中有多个数据集，且问题没有指名",
                task_type="data_analysis",
                options=[
                    {"kind": "dataset", "dataset_id": item.id, "label": item.name,
                     "columns": [str(column.get("name")) for column in item.columns]}
                    for item in datasets
                ],
            )
        )
        return resolved

    resolved.dataset_ids = chosen
    resolved.method = request.method or infer_method(request.segment or request.question)
    tables = [store.get(dataset_id, box_id) for dataset_id in chosen]
    owned = [table.dataset for table in tables if table is not None]
    mappings, problems, mapping_warnings, mapping_code = resolve_mappings(
        request, owned, resolved.method
    )
    resolved.warnings.extend(mapping_warnings)
    if problems:
        resolved.needs_input.extend(problems)
        resolved.error_code = mapping_code
        return resolved
    resolved.mappings = mappings
    return resolved


def resolve_mappings(
    request: TaskRequest, datasets: Sequence[Any], method: str | None
) -> tuple[list[dict[str, Any]], list[NeedsInput], list[str], str | None]:
    """Validate a supplied mapping, or infer one only where a single column can do.

    Inferred mappings come back with a warning and ``review_status`` left ``pending`` by
    the caller, so a computed number stays distinguishable from a confirmed fact.
    """

    required = _REQUIRED_MAPPINGS.get(method or SUMMARY, ("value",))
    provided = [dict(item) for item in request.variable_mappings if isinstance(item, dict)]
    if provided:
        accepted: list[dict[str, Any]] = []
        problems: list[NeedsInput] = []
        unknown_column = False
        for item in provided:
            role = str(item.get("role") or "")
            column_name = str(item.get("column_name") or "")
            owner = _column_owner(datasets, item.get("dataset_id"), column_name)
            if owner is None:
                unknown_column = True
                problems.append(
                    NeedsInput(
                        field=f"variable_mappings.{role or 'column'}",
                        prompt=f"当前数据集中找不到列「{column_name}」，请从下面的列中选择。",
                        reason="列名不存在或不属于该数据集",
                        task_type="data_analysis",
                        options=_column_options(datasets, numeric_only=role in ("x", "y", "value")),
                    )
                )
                continue
            accepted.append({**item, "dataset_id": owner.id, "column_name": column_name})
        effective_roles = {str(item.get("role")) for item in accepted}
        if method == SEPARATE_ANALYSIS and "y" in effective_roles:
            # Separate analysis accepts either an explicit y or a generic value
            # column; they name the same role in this method.
            effective_roles.add("value")
        missing = [role for role in required if role not in effective_roles]
        for role in missing:
            problems.append(
                NeedsInput(
                    field=f"variable_mappings.{role}",
                    prompt=f"{METHOD_LABELS.get(method or SUMMARY, method or SUMMARY)}"
                    f"还需要指定{_role_label(role)}。",
                    reason="变量映射不完整",
                    task_type="data_analysis",
                    options=_column_options(datasets, numeric_only=role != "group"),
                )
            )
        if problems:
            return [], problems, [], (TASK_COLUMN_NOT_FOUND if unknown_column else None)
        return (
            accepted,
            [],
            [
                "变量映射来自请求；未经用户确认的映射只作为本次分析的输入，"
                "不写入已确认事实。"
            ],
            None,
        )

    return _infer_mappings(datasets, required)


def _infer_mappings(
    datasets: Sequence[Any], required: tuple[str, ...]
) -> tuple[list[dict[str, Any]], list[NeedsInput], list[str], str | None]:
    inferred: list[dict[str, Any]] = []
    problems: list[NeedsInput] = []
    for role in required:
        candidates: list[dict[str, Any]] = []
        for dataset in datasets:
            for column in dataset.columns:
                if _column_fits_role(column, role):
                    candidates.append(
                        {"role": role, "dataset_id": dataset.id, "column_name": column.get("name")}
                    )
        if len(candidates) == 1:
            inferred.append(candidates[0])
            continue
        problems.append(
            NeedsInput(
                field=f"variable_mappings.{role}",
                prompt=f"需要唯一确定{_role_label(role)}，当前有 {len(candidates)} 个候选列，请选择。"
                if candidates
                else f"数据集中没有可作为{_role_label(role)}的列，请确认数据是否已录入。",
                reason="候选列不唯一" if candidates else "没有符合条件的列",
                task_type="data_analysis",
                options=_column_options(datasets, numeric_only=role != "group"),
            )
        )
    if problems:
        return [], problems, [], None
    return (
        inferred,
        [],
        [
            "变量映射按唯一候选列推断（"
            + "、".join(f"{item['role']}→{item['column_name']}" for item in inferred)
            + "），核对状态为 pending，用户确认前不作为已确认事实。"
        ],
        None,
    )


def _column_fits_role(column: dict[str, Any], role: str) -> bool:
    data_type = column.get("data_type")
    if role == "group":
        return data_type in ("category", "datetime")
    if data_type != "number":
        return False
    if role == "y":
        return column.get("role") == "dependent"
    if role == "x":
        return column.get("role") in ("independent", "condition", "unknown")
    return True


def infer_method(text: str) -> str:
    if _SEPARATE_TERMS.search(text or ""):
        return SEPARATE_ANALYSIS
    if _FIT_TERMS.search(text or ""):
        return CURVE_FIT
    if _COMPARE_TERMS.search(text or ""):
        return GROUP_COMPARISON
    return SUMMARY


# --- shared helpers ----------------------------------------------------------


def _papers(workspace: TaskWorkspace, box_id: str) -> list[Paper]:
    return sorted(
        workspace.papers.papers(box_id), key=lambda item: (item.created_at, item.id)
    )


def _specified(request: TaskRequest, papers: Sequence[Paper]) -> list[str] | None:
    """The papers the request names.

    ``[]`` means "nothing was named"; ``None`` means an id was named that this box
    cannot see, which the caller must refuse rather than quietly replace.
    """

    known = {item.id for item in papers}
    if request.paper_ids:
        if any(paper_id not in known for paper_id in request.paper_ids):
            return None
        return list(dict.fromkeys(request.paper_ids))
    text = request.segment or request.question or ""
    mentioned = [item.id for item in papers if _title_mentioned(text, item)]
    if mentioned:
        return mentioned
    ordinal = _ORDINAL_RE.search(text)
    if ordinal:
        index = _ORDINALS.get(ordinal.group(1))
        if index is None and ordinal.group(1).isdigit():
            index = int(ordinal.group(1))
        if index and 1 <= index <= len(papers):
            return [papers[index - 1].id]
    return []


def _title_mentioned(text: str, paper: Paper) -> bool:
    haystack = _normalize(text)
    if paper.doi and paper.doi.lower() in (text or "").lower():
        return True
    title = _normalize(paper.title or "")
    if len(title) >= 6 and title in haystack:
        return True
    if len(title) < 6:
        return False
    # A shortened mention: most of the title's meaningful tokens appear in the question.
    tokens = [
        token
        for token in re.split(r"[^0-9a-z一-鿿]+", str(paper.title or "").lower())
        if len(token) >= 3
    ]
    if not tokens:
        return False
    hits = sum(1 for token in tokens if token in haystack)
    return hits / len(tokens) >= 0.6


def _rank_papers(
    workspace: TaskWorkspace,
    box_id: str,
    query: str,
    *,
    user_id: str | None = None,
) -> list[Paper]:
    """The papers task 4.2's retrieval would answer with, best match first.

    Only ``paper_span`` sources are recalled: an experiment card or a note can answer a
    question, but it cannot tell the router *which paper* a request is about. A run
    that failed (no index, no access) yields no candidates, and the caller then asks
    the user to choose instead of guessing — a missing ranking is never a licence to
    pick the first paper in the box.
    """

    result = retrieve(
        box_id=box_id,
        question=query,
        papers=workspace.papers,
        registry=workspace.registry,
        user_id=user_id,
        config={
            "sources": ["paper_span"],
            "min_relevance": _MIN_RELEVANCE,
            "limit": _RETRIEVAL_LIMIT,
        },
    )
    if result.failed:
        return []
    best: dict[str, float] = {}
    for item in result.items:
        paper_id = item.provenance.get("paper_id")
        if not paper_id:
            continue
        best[paper_id] = max(best.get(paper_id, 0.0), item.relevance)
    ranked = sorted(best.items(), key=lambda item: (-item[1], item[0]))
    if not ranked:
        return []
    if len(ranked) > 1 and ranked[0][1] < ranked[1][1] * _RELEVANCE_MARGIN:
        # Two papers match about equally: the request is ambiguous, and rule 8 says
        # ask rather than summarise the wrong one.
        return []
    papers = {item.id: item for item in _papers(workspace, box_id)}
    return [papers[paper_id] for paper_id, _ in ranked if paper_id in papers]


def _invisible_papers(request: TaskRequest, task_type: str) -> ResolvedInputs:
    return ResolvedInputs(
        error_code=TASK_PAPER_NOT_IN_BOX,
        needs_input=[
            NeedsInput(
                field="paper_ids",
                prompt="请求的论文不在当前课题盒子中，请重新选择。",
                reason="论文不属于该盒子或尚未导入",
                task_type=task_type,
            )
        ],
    )


def _paper_options(papers: Iterable[Paper]) -> list[dict[str, Any]]:
    return [
        {
            "kind": "paper",
            "paper_id": paper.id,
            "label": paper.title or paper.file_name or paper.id,
            "year": paper.year,
        }
        for paper in papers
    ]


def _column_options(
    datasets: Iterable[Any], *, numeric_only: bool = False
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for dataset in datasets:
        for column in dataset.columns:
            if numeric_only and column.get("data_type") != "number":
                continue
            unit = column.get("unit")
            out.append(
                {
                    "kind": "column",
                    "dataset_id": dataset.id,
                    "column_name": column.get("name"),
                    "data_type": column.get("data_type"),
                    "unit": unit,
                    "label": f"{dataset.name} · {column.get('display_name') or column.get('name')}"
                    + (f"（{unit}）" if unit else ""),
                }
            )
    return out


def _column_owner(datasets: Sequence[Any], dataset_id: Any, column_name: str) -> Any:
    for dataset in datasets:
        if dataset_id and dataset.id != dataset_id:
            continue
        if find_column(dataset, column_name) is not None:
            return dataset
    return None


def _no_papers(task_type: str) -> NeedsInput:
    return NeedsInput(
        field="paper_ids",
        prompt="这个课题盒子中还没有论文，请先导入 PDF 或粘贴论文正文。",
        reason="盒子内没有可检索的资料",
        task_type=task_type,
    )


def _role_label(role: str) -> str:
    return {
        "x": "自变量列（x）",
        "y": "因变量列（y）",
        "group": "分组列",
        "value": "数值列",
    }.get(role, role)


def _normalize(text: Any) -> str:
    return re.sub(r"[\s_\-/()（）\[\]《》\"'“”]", "", str(text or "")).lower()
