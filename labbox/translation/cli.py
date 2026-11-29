"""Command line demo for task 3.5: translate parsed evidence spans, retry failures.

    python -m labbox.translation.cli demo
    python -m labbox.translation.cli translate --index idx.json --box-id box-demo --target-lang zh
    python -m labbox.translation.cli retry --task task.json --index idx.json

`demo` is the acceptance walkthrough. It runs against `DevPlaceholderClient`,
which echoes the source text under a 【DEV未翻译…】 marker: the shapes, mapping,
statuses and retry behaviour are real, the words are not. A real model is not
configured in this repository yet, so no output here proves provider behaviour.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ..parsing import PaperStore, parse_pasted_text
from ..parsing.models import ProcessingStatus
from .chunk import split_unit_text
from .client import TranslationRequest, TranslationResponse, TranslatedUnit
from .dev_client import DevPlaceholderClient
from .errors import CLIENT_FAILED, TranslationError
from .models import TranslationSettings, TranslationTask, task_from_dict, translation_response
from .service import TranslationService

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"

DEMO_BOX = "box-demo-35"


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _short(text: str | None, limit: int = 62) -> str:
    if not text:
        return "null"
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= limit else one_line[:limit] + "…"


def _print_task(task: TranslationTask, *, show_segments: bool = True, limit: int = 4) -> None:
    progress = task.progress
    print(
        f"    status={task.processing_status} target={task.target_language or 'null'} "
        f"completed={progress['completed']} failed={progress['failed']} "
        f"pending={progress['pending']} skipped_existing={progress['skipped_existing']}"
    )
    if task.error:
        print(f"    error: {task.error.code} retryable={str(task.error.retryable).lower()}")
    for warning in task.warnings:
        print(f"    warning: {warning}")
    if not show_segments:
        return
    for segment in task.segments[:limit]:
        mark = "OK" if segment.processing_status == "completed" else "NG"
        line = (
            f"    [{mark}] paragraph={segment.paragraph_index} "
            f"evidence_id={segment.evidence_id[:8]} units={segment.unit_count} "
            f"status={segment.processing_status}"
        )
        if segment.error:
            line += f" error={segment.error.code} retryable={str(segment.error.retryable).lower()}"
        print(line)
        print(f"         -> {_short(segment.translated_text)}")
    if len(task.segments) > limit:
        print(f"    …另有 {len(task.segments) - limit} 段")


class _ScriptedClient(DevPlaceholderClient):
    """Demo double that breaks on purpose, once per paragraph so a retry can pass.

    Three distinct failure shapes, because the service treats them differently:

    * `blank_paragraphs` - the model answers but skips a paragraph, so only that
      paragraph fails and its neighbours keep their translation.
    * `fail_paragraphs` - the model call itself errors, which is batch-wide
      information: every paragraph in that batch is refused and stays retryable.
    * `drop_last_unit` - one answer fewer than asked, so the mapping cannot be
      trusted and nothing is written.
    """

    def __init__(
        self,
        *,
        blank_paragraphs: tuple[int, ...] = (),
        fail_paragraphs: tuple[int, ...] = (),
        drop_last_unit: bool = False,
    ) -> None:
        super().__init__()
        self.blank_paragraphs = set(blank_paragraphs)
        self.fail_paragraphs = set(fail_paragraphs)
        self.drop_last_unit = drop_last_unit
        self.fired: set[tuple[str, int]] = set()

    def _fire(self, kind: str, paragraph_index: int | None) -> bool:
        if paragraph_index is None:
            return False
        key = (kind, paragraph_index)
        if key in self.fired:
            return False
        self.fired.add(key)
        return True

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        self.calls.append(request)
        marker = self.marker.format(language=request.target_language)
        if any(self._fire("batch", unit.paragraph_index) for unit in request.units
               if unit.paragraph_index in self.fail_paragraphs):
            raise TranslationError(
                CLIENT_FAILED,
                details={"paragraphs": sorted(
                    {u.paragraph_index for u in request.units if u.paragraph_index is not None}
                )},
            )
        units: list[TranslatedUnit] = []
        for unit in request.units:
            if unit.paragraph_index in self.blank_paragraphs and self._fire(
                "blank", unit.paragraph_index
            ):
                units.append(TranslatedUnit(unit_id=unit.unit_id, index=len(units), text=None))
                continue
            units.append(
                TranslatedUnit(
                    unit_id=unit.unit_id, index=len(units), text=f"{marker}{unit.text}"
                )
            )
        if self.drop_last_unit and len(units) > 1:
            units = units[:-1]
        return TranslationResponse(units=units)


class _GuardProbeClient:
    """Non-placeholder double: shows the content guards refusing bad answers.

    Nothing it returns is ever written, so this case demonstrates rejection only.
    """

    client_name = "cli_guard_probe"

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        units = []
        for index, unit in enumerate(request.units):
            if index == 0:
                # Looks like a truncated response: far shorter than the source.
                units.append(
                    TranslatedUnit(unit_id=unit.unit_id, index=index, text=unit.text[:6])
                )
            else:
                # Source echoed back unchanged: not translated at all.
                units.append(
                    TranslatedUnit(unit_id=unit.unit_id, index=index, text=unit.text)
                )
        return TranslationResponse(units=units)


def _demo_paper(store: PaperStore, *, box_id: str, paragraphs: list[str]) -> str:
    result = parse_pasted_text("\n\n".join(paragraphs), box_id=box_id)
    if result.failed:
        raise SystemExit(f"演示样例解析失败：{result.error.code} {result.error.message}")
    store.add(result)
    assert result.paper is not None
    return result.paper.id


def _case_header(number: int, text: str) -> None:
    print("-" * 78)
    print(f"[{number}] {text}")


def command_demo(args: argparse.Namespace) -> int:
    print("=" * 78)
    print("研盒 LabBox 任务 3.5 翻译演示")
    print("客户端：占位/脚本客户端（输出不是真实译文，见 client_kind 与 warnings）")
    print("=" * 78)

    store = PaperStore()

    # 1 - paragraph order, evidence_id mapping, original text preserved
    paper_id = _demo_paper(
        store,
        box_id=args.box_id,
        paragraphs=[
            "Biochar was produced by slow pyrolysis at 500 degrees Celsius for 2 h.",
            "The adsorption capacity reached 46.2 mg/g at pH 3 within 120 min under 100 rpm.",
            "Pseudo-second-order kinetics fitted the data with R2 above 0.999.",
        ],
    )
    client = DevPlaceholderClient()
    service = TranslationService(store, client)
    task = service.start(paper_id, box_id=args.box_id, target_language="zh")
    _case_header(1, "三段正文按段落顺序翻译，原文与译文共用 evidence_id")
    _print_task(task)
    first = store.spans(args.box_id, paper_id=paper_id)[0]
    print(f"    原文保留：{first.text[:40]}… language={first.language}")
    print(f"    模型调用：{len(client.calls)} 批 / {client.requested_units} 单元")

    # 2 - batch limits and long-paragraph sub-unit merge
    long_paper_id = _demo_paper(
        store,
        box_id=args.box_id,
        paragraphs=[
            f"Paragraph {index} describes batch {index} of the long paper with enough words to matter. "
            * 3
            for index in range(9)
        ],
    )
    batched_client = DevPlaceholderClient()
    limited = TranslationSettings(max_unit_chars=120, max_batch_chars=200, max_batch_units=2)
    batched_service = TranslationService(store, batched_client, settings=limited)
    batched_task = batched_service.start(long_paper_id, box_id=args.box_id, target_language="zh")
    _case_header(2, "分批上限 max_unit_chars=120 / max_batch_chars=200 / max_batch_units=2")
    print(
        f"    批次数：{len(batched_client.calls)}，单元总数：{batched_client.requested_units}，"
        f"最长批次：{max(request.total_chars for request in batched_client.calls)} 字符"
    )
    for number, request in enumerate(batched_client.calls[:4]):
        print(
            f"      batch {number}: units={len(request.units)} chars={request.total_chars} "
            f"paragraphs={sorted({u.paragraph_index for u in request.units})}"
        )
    print(f"      …其余 {len(batched_client.calls) - 4} 批同样受上限约束")
    _print_task(batched_task, limit=1)
    split_first = split_unit_text(store.spans(args.box_id, paper_id=long_paper_id)[0].text, 120)
    print(
        f"    首段拆为 {len(split_first)} 个子单元（单元长度 {[len(p) for p in split_first]}），"
        "全部返回后拼回该段"
    )

    # 3 - one paragraph fails -> partial -> retry only that paragraph
    flaky_id = _demo_paper(
        store,
        box_id=args.box_id,
        paragraphs=[
            "Methylene blue concentration was measured at 664 nm with a UV-Vis spectrophotometer.",
            "The removal efficiency decreased when the initial concentration rose from 10 to 50 mg/L.",
            "Regeneration after three cycles kept 78.4 percent of the original capacity.",
        ],
    )
    flaky = _ScriptedClient(blank_paragraphs=(1,))
    flaky_service = TranslationService(store, flaky)
    partial = flaky_service.start(flaky_id, box_id=args.box_id, target_language="zh")
    _case_header(3, "第 1 段模型返回空内容 -> partial，其他段译文保留")
    _print_task(partial, limit=3)
    survivors = {
        segment.evidence_id: segment.translated_text
        for segment in partial.segments
        if segment.processing_status == "completed"
    }
    retried = flaky_service.retry(partial.id)
    print("    retry 后：")
    _print_task(retried, limit=3)
    last_call = flaky.calls[-1]
    unchanged = all(
        (segment := retried.segment(evidence_id)) is not None
        and segment.translated_text == text
        for evidence_id, text in survivors.items()
    )
    print(
        f"    成功片段未被覆盖：{unchanged}；重试批次仅提交 "
        f"{[u.paragraph_index for u in last_call.units]} 段（原失败段：[1]）"
    )

    # 4 - batch-wide model error
    batch_fail_id = _demo_paper(
        store,
        box_id=args.box_id,
        paragraphs=[
            "Column tests ran at 298 K with a bed height of 12 cm and a flow rate of 5 mL/min.",
            "Breakthrough appeared at 45 bed volumes for the raw biochar and 78 for the modified one.",
        ],
    )
    batch_service = TranslationService(store, _ScriptedClient(fail_paragraphs=(0,)))
    batch_failed = batch_service.start(batch_fail_id, box_id=args.box_id, target_language="zh")
    _case_header(4, "模型调用整批报错：同批段落全部标记失败且可重试，不写入任何半成品")
    _print_task(batch_failed, limit=2)
    retried_batch = batch_service.retry(batch_failed.id)
    print(f"    retry 后 status={retried_batch.processing_status} "
          f"completed={retried_batch.progress['completed']}")

    # 5 - mapping cannot be trusted
    bad_id = _demo_paper(
        store,
        box_id=args.box_id,
        paragraphs=[
            "Equilibrium data followed the Langmuir isotherm more closely than the Freundlich model.",
            "The maximum adsorption capacity was 62.1 mg/g at 298 K.",
            "Thermodynamic parameters indicated a spontaneous endothermic process.",
        ],
    )
    dropping_service = TranslationService(store, _ScriptedClient(drop_last_unit=True))
    mismatch = dropping_service.start(bad_id, box_id=args.box_id, target_language="zh")
    _case_header(5, "模型少返回一条：整批判为 TRANSLATE_MAPPING_MISMATCH，不写任何译文")
    _print_task(mismatch, limit=2)
    written = sum(
        1 for span in store.spans(args.box_id, paper_id=bad_id) if span.translated_text
    )
    print(f"    该论文已写入译文数量：{written}")

    # 6 - content guards
    guard_id = _demo_paper(
        store,
        box_id=args.box_id,
        paragraphs=[
            "Adsorption equilibrium was reached within 90 min for all initial concentrations tested.",
            "The pseudo-second-order rate constant was 0.012 g per mg per minute at 298 K.",
        ],
    )
    guard_service = TranslationService(store, _GuardProbeClient())
    guarded = guard_service.start(guard_id, box_id=args.box_id, target_language="zh")
    _case_header(6, "疑似截断与原样返回：内容守卫拒绝写入（非占位客户端，语言校验生效）")
    _print_task(guarded, limit=2)

    # 7 - request rejection: missing target language
    _case_header(7, "未指定目标语言：请求直接失败，data 为空，不猜测语言")
    rejected = service.start(bad_id, box_id=args.box_id, target_language="")
    _print_task(rejected, show_segments=False)
    envelope = translation_response(rejected, request_id="req-demo")
    print(f"    统一响应 data={envelope['data']} status={envelope['processing_status']}")

    # 8 - another target language is never overwritten
    sample = SAMPLES / "synthetic_pasted_zh.txt"
    zh_text = (
        sample.read_text(encoding="utf-8")
        if sample.is_file()
        else "吸附平衡在 24 h 内达到，溶液初始浓度为 10 mg/L，振荡转速保持在 100 rpm 每分钟。"
    )
    conflict_paper = _demo_paper(store, box_id=args.box_id, paragraphs=[zh_text])
    conflict_span = store.spans(args.box_id, paper_id=conflict_paper)[0]
    conflict_span.translated_text = "【手工写入的历史译文·ja】" + conflict_span.text
    conflict_span.translated_language = "ja"
    conflict_span.translation_status = "completed"
    _case_header(8, "片段已有 ja 译文（此处手工写入模拟），再请求 en：保留原译文并给出 LANGUAGE_CONFLICT")
    conflict_task = service.start(conflict_paper, box_id=args.box_id, target_language="en")
    _print_task(conflict_task, limit=2)
    print(
        f"    原 ja 译文仍在：{(conflict_span.translated_text or '')[:36]}… "
        f"translated_language={conflict_span.translated_language}"
    )

    print("-" * 78)
    print("演示结束。真实模型接入：实现 labbox.translation.client.TranslationClient 并注入。")
    return 0


def command_translate(args: argparse.Namespace) -> int:
    store = _load_store(args.index)
    client: Any
    if args.client == "placeholder":
        client = DevPlaceholderClient()
    else:
        print(
            "尚未配置真实翻译服务：请用 --client placeholder 做界面联调，"
            "或在代码中注入实现 TranslationClient 的模型客户端。",
            file=sys.stderr,
        )
        return 2

    paper_id = args.paper_id or _first_paper_id(store, args.box_id)
    if paper_id is None:
        print(f"盒子 {args.box_id} 内没有论文，请先用 labbox-parse 生成索引。", file=sys.stderr)
        return 2

    settings = TranslationSettings(
        max_unit_chars=args.max_unit_chars,
        max_batch_chars=args.max_batch_chars,
        max_batch_units=args.max_batch_units,
    )
    service = TranslationService(store, client, settings=settings)
    evidence_ids = args.evidence_id or None
    task = service.start(
        paper_id,
        box_id=args.box_id,
        target_language=args.target_lang,
        evidence_ids=evidence_ids,
        overwrite_existing=args.overwrite,
    )
    _print_task(task, limit=args.show)
    if args.json:
        Path(args.json).write_text(_dump(task.to_dict()) + "\n", encoding="utf-8")
        print(f"task written     : {args.json}")
    if args.response_json:
        Path(args.response_json).write_text(
            _dump(translation_response(task, request_id=args.request_id)) + "\n", encoding="utf-8"
        )
        print(f"response written : {args.response_json}")
    return 0 if task.processing_status != ProcessingStatus.FAILED.value else 1


def command_retry(args: argparse.Namespace) -> int:
    store = _load_store(args.index)
    payload = json.loads(Path(args.task).read_text(encoding="utf-8"))
    task = task_from_dict(payload)
    client = DevPlaceholderClient()
    service = TranslationService(store, client)
    retried = service.retry(task, overwrite_existing=args.overwrite)
    _print_task(retried, limit=args.show)
    if args.json:
        Path(args.json).write_text(_dump(retried.to_dict()) + "\n", encoding="utf-8")
        print(f"task written     : {args.json}")
    return 0 if retried.processing_status != ProcessingStatus.FAILED.value else 1


def _load_store(path: str | None) -> PaperStore:
    if not path:
        raise SystemExit("需要 --index：先用 labbox-parse parse --json 生成索引文件")
    index = Path(path)
    if not index.is_file():
        raise SystemExit(f"找不到索引文件：{path}")
    return PaperStore.load(json.loads(index.read_text(encoding="utf-8")))


def _first_paper_id(store: PaperStore, box_id: str) -> str | None:
    papers = store.papers(box_id)
    return papers[0].id if papers else None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-translate",
        description="LabBox 论文段落翻译（任务 3.5）：分批翻译、段落映射、失败重试",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    translate_cmd = sub.add_parser("translate", help="翻译一个论文的证据片段")
    translate_cmd.add_argument("--index", required=True, help="labbox-parse 生成的索引 JSON")
    translate_cmd.add_argument("--box-id", required=True)
    translate_cmd.add_argument("--paper-id")
    translate_cmd.add_argument("--target-lang", required=True, help="目标语言代码，例如 zh")
    translate_cmd.add_argument(
        "--client", choices=("placeholder", "model"), default="placeholder",
        help="placeholder=联调占位客户端；model 需自行注入 TranslationClient",
    )
    translate_cmd.add_argument("--evidence-id", action="append", help="只翻译指定片段，可重复")
    translate_cmd.add_argument("--overwrite", action="store_true", help="覆盖已有译文（默认不覆盖）")
    translate_cmd.add_argument("--max-unit-chars", type=int, default=800)
    translate_cmd.add_argument("--max-batch-chars", type=int, default=4000)
    translate_cmd.add_argument("--max-batch-units", type=int, default=32)
    translate_cmd.add_argument("--json", help="把 TranslationTask 写入该文件")
    translate_cmd.add_argument("--response-json", help="把统一响应写入该文件")
    translate_cmd.add_argument("--request-id")
    translate_cmd.add_argument("--show", type=int, default=5, help="打印前 N 段结果")
    translate_cmd.set_defaults(func=command_translate)

    retry_cmd = sub.add_parser("retry", help="仅重试失败片段")
    retry_cmd.add_argument("--task", required=True, help="translate --json 生成的任务文件")
    retry_cmd.add_argument("--index", required=True)
    retry_cmd.add_argument("--overwrite", action="store_true")
    retry_cmd.add_argument("--json", help="把重试后的任务写回文件")
    retry_cmd.add_argument("--show", type=int, default=5)
    retry_cmd.set_defaults(func=command_retry)

    demo_cmd = sub.add_parser("demo", help="跑一遍验收演示")
    demo_cmd.add_argument("--box-id", default=DEMO_BOX)
    demo_cmd.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except (AttributeError, ValueError):  # pragma: no cover - non-console stdout
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except TranslationError as exc:
        print(f"翻译失败：{exc.code} {exc.message}", file=sys.stderr)
        return 2
    except (LookupError, ValueError) as exc:
        print(f"无法处理请求：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
