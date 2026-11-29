"""Command line entry for task 3.6: extract experiment information, then prove it.

    python -m labbox.extraction.cli extract --pdf samples/synthetic_experiment_paper.pdf \\
        --box-id box-demo --json experiments.json
    python -m labbox.extraction.cli audit --index index.json --experiments experiments.json
    python -m labbox.extraction.cli demo

`extract` writes the contract section 10 async response; `audit` re-checks every
record against the parsed fragments, which is how the traceability promise can be
demonstrated without reading the code.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ..parsing.cli import SAMPLES, _dump
from ..parsing.models import async_response
from ..parsing.parser import parse_pdf_file, parse_pasted_text
from ..parsing.store import PaperStore, StoreError
from .errors import ExtractionError
from .models import ExperimentInfo, ExtractionResult, experiment_from_dict
from .extractor import extract_from_store
from .validation import audit_provenance

CATEGORY_ORDER = ("materials", "methods", "variables", "conditions", "results")
CATEGORY_TITLES = {
    "materials": "材料",
    "methods": "方法",
    "variables": "变量",
    "conditions": "实验参数与条件",
    "results": "实验结果",
}


def _load_index(path: str) -> PaperStore:
    index = Path(path)
    if not index.is_file():
        raise StoreError(f"找不到解析索引：{path}（请用 labbox-parsing.cli parse --json 生成）")
    return PaperStore.load(json.loads(index.read_text(encoding="utf-8")))


def _print_entry(entry: Any, indent: str) -> None:
    value = entry.raw_value if entry.raw_value is not None else "null"
    normalized = ""
    if entry.normalized_value is not None:
        unit = entry.normalized_unit or ""
        normalized = f" -> {entry.normalized_value}{unit}"
    role = f" role={entry.role}" if getattr(entry, "role", None) else ""
    evidence = ",".join(span_id[:8] for span_id in entry.evidence_ids) or "无出处"
    print(
        f"{indent}{entry.name}: 「{value}」{normalized} "
        f"[{entry.review_status}{role}] evidence_ids={evidence}"
    )


def _print_record(record: ExperimentInfo, position: int) -> None:
    title = record.name or "（论文未给出实验或处理组名称）"
    print(f"\n记录 {position}. {title}  [{record.review_status}]  id={record.id[:8]}")
    print(f"   research_object : {record.research_object or 'null'}")
    for evidence_key, ids in record.field_evidence.items():
        print(f"   field_evidence[{evidence_key}] = {', '.join(i[:8] for i in ids)}")
    for category in CATEGORY_ORDER:
        entries = getattr(record, category)
        print(f"   {CATEGORY_TITLES[category]}（{len(entries)}）")
        for entry in entries:
            _print_entry(entry, "     - ")
    print(f"   论文陈述的局限（{len(record.limitations)}）")
    for position_local, text in enumerate(record.limitations):
        ids = record.field_evidence.get(f"limitations[{position_local}]", [])
        print(f"     - 「{text}」 evidence_ids={', '.join(i[:8] for i in ids) or '无出处'}")


def _print_result(result: ExtractionResult) -> None:
    print(f"processing_status: {result.status.value}")
    if result.failed:
        error = result.error
        print(f"error.code      : {error.code}")
        print(f"error.message   : {error.message}")
        print(f"error.retryable : {str(error.retryable).lower()}")
        print(f"error.details   : {_dump(error.details)}")
        return
    print(f"paper_id        : {result.paper_id}")
    print(f"box_id          : {result.box_id}")
    print(f"experiments     : {len(result.records)}")
    print(f"warnings        : {len(result.warnings)}")
    for warning in result.warnings:
        print(f"  - {warning}")
    for position, record in enumerate(result.records, start=1):
        _print_record(record, position)


def command_extract(args: argparse.Namespace) -> int:
    if args.index:
        store = _load_index(args.index)
        if not args.paper_id:
            papers = store.papers(args.box_id)
            if len(papers) != 1:
                print(
                    f"该盒子中有 {len(papers)} 篇论文，请用 --paper-id 指定其中一篇。",
                    file=sys.stderr,
                )
                return 2
            paper_id = papers[0].id
        else:
            paper_id = args.paper_id
        result = extract_from_store(store, box_id=args.box_id, paper_id=paper_id)
    else:
        if args.pdf:
            path = Path(args.pdf)
            if not path.is_file():
                print(f"找不到文件：{args.pdf}", file=sys.stderr)
                return 2
            parsed = parse_pdf_file(path, box_id=args.box_id)
        elif args.text_file:
            raw = Path(args.text_file).read_text(encoding="utf-8")
            parsed = parse_pasted_text(raw, box_id=args.box_id)
        elif args.text:
            parsed = parse_pasted_text(args.text, box_id=args.box_id)
        else:
            print("请用 --pdf、--text-file、--text 或 --index 提供论文内容。", file=sys.stderr)
            return 2
        if parsed.failed:
            print("论文解析失败，未做实验信息提取。", file=sys.stderr)
            print(f"  {parsed.error.code}: {parsed.error.message}", file=sys.stderr)
            return 1
        store = PaperStore()
        store.add(parsed)
        result = extract_from_store(store, box_id=args.box_id, paper_id=parsed.paper.id)
        if args.store_index:
            Path(args.store_index).write_text(_dump(store.export()), encoding="utf-8")
            print(f"index written   : {args.store_index}")

    _print_result(result)
    if args.json:
        Path(args.json).write_text(_dump(async_response(result)), encoding="utf-8")
        print(f"\nresponse written : {args.json}")
    return 0 if not result.failed else 1


def command_audit(args: argparse.Namespace) -> int:
    store = _load_index(args.index)
    payload = json.loads(Path(args.experiments).read_text(encoding="utf-8"))
    documents = payload.get("data") or {}
    records = [experiment_from_dict(raw) for raw in documents.get("experiments", [])]
    spans = store.spans(args.box_id, paper_id=documents.get("paper_id"))
    problems = audit_provenance(records, spans)

    print(f"待审计记录 {len(records)} 条，出处片段 {len(spans)} 条")
    if problems:
        print(f"发现 {len(problems)} 个问题：")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("全部通过：每条结构化取值、研究对象与局限都能回到本论文的原文片段。")
    for record in records:
        grounded = sum(1 for entry in record.entries() if entry.evidence_ids)
        print(
            f"  · {record.name or record.id[:8]}：{grounded} 个条目带出处，"
            f"field_evidence {len(record.field_evidence)} 项，limitations {len(record.limitations)} 条"
        )
    return 0


def command_demo(args: argparse.Namespace) -> int:
    store = PaperStore()
    cases = [
        (
            "两组生物炭（合成 PDF）",
            parse_pdf_file(SAMPLES / "synthetic_experiment_paper.pdf", box_id=args.box_id),
        ),
        (
            "单组完整报告（合成中文文本）",
            parse_pasted_text(
                (SAMPLES / "synthetic_experiment_zh.txt").read_text(encoding="utf-8"),
                box_id=args.box_id,
            ),
        ),
        (
            "只有引言，无实验信息（现场粘贴）",
            parse_pasted_text(
                "Dyes discharged from textile effluents remain a persistent water "
                "quality problem, and low-cost sorbents are widely discussed in the "
                "literature.",
                box_id=args.box_id,
            ),
        ),
    ]

    print("=" * 78)
    print("研盒 LabBox 任务 3.6 实验信息提取演示（样例均为脚本合成，非真实论文）")
    print("=" * 78)
    for label, parsed in cases:
        if parsed.failed:
            print(f"\n【{label}】解析失败：{parsed.error.code} {parsed.error.message}")
            continue
        store.add(parsed)
        result = extract_from_store(store, box_id=args.box_id, paper_id=parsed.paper.id)
        if result.failed:
            print(f"\n【{label}】status=failed")
            print(f"  error={result.error.code}：{result.error.message}")
            continue
        problems = audit_provenance(
            result.records, store.spans(args.box_id, paper_id=parsed.paper.id)
        )
        head = (
            f"records={len(result.records)} warnings={len(result.warnings)} "
            f"出处审计={'通过' if not problems else f'{len(problems)} 个问题'}"
        )
        print(f"\n【{label}】status={result.status.value}  {head}")
        for warning in result.warnings:
            print(f"  - {warning}")
        for position, record in enumerate(result.records, start=1):
            counts = " ".join(
                f"{CATEGORY_TITLES[category]}={len(getattr(record, category))}"
                for category in CATEGORY_ORDER
            )
            print(
                f"  记录 {position}: {record.name or '（未命名）'} | {record.review_status} | "
                f"{counts} | 局限={len(record.limitations)} | 出处={len(record.evidence_ids)} 条"
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-extract",
        description="LabBox 实验信息提取（任务 3.6）：证据片段 -> ExperimentInfo + 逐项出处",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    extract_cmd = sub.add_parser("extract", help="提取一篇论文的实验信息")
    extract_cmd.add_argument("--pdf", help="PDF 文件路径（现场解析后提取）")
    extract_cmd.add_argument("--text", help="直接粘贴的正文")
    extract_cmd.add_argument("--text-file", help="包含粘贴正文的文本文件")
    extract_cmd.add_argument("--index", help="任务 3.2 生成的解析索引 JSON")
    extract_cmd.add_argument("--paper-id", help="索引中含多篇论文时指定其之一")
    extract_cmd.add_argument("--box-id", required=True, help="所属课题盒子 ID")
    extract_cmd.add_argument("--json", help="把统一响应写入该 JSON 文件")
    extract_cmd.add_argument("--store-index", help="现场解析时把索引另存到该文件")
    extract_cmd.add_argument("--request-id", help="可选：外部请求 ID")
    extract_cmd.set_defaults(func=command_extract)

    audit_cmd = sub.add_parser("audit", help="校验每条取值能否回到原文片段")
    audit_cmd.add_argument("--index", required=True, help="解析索引 JSON")
    audit_cmd.add_argument("--experiments", required=True, help="extract --json 生成的响应")
    audit_cmd.add_argument("--box-id", required=True)
    audit_cmd.set_defaults(func=command_audit)

    demo_cmd = sub.add_parser("demo", help="跑一遍提取样例并演示出处审计")
    demo_cmd.add_argument("--box-id", default="box-demo")
    demo_cmd.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ExtractionError, StoreError) as exc:
        print(f"提取失败：{exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"文件不存在：{exc.filename}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
