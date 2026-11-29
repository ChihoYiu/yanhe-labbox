"""Command line demo for task 3.3: paper metadata extraction.

    python -m labbox.metadata.cli extract --pdf samples/synthetic_paper.pdf --box-id demo
    python -m labbox.metadata.cli extract --index demo.json --paper-id <id> --confirm year
    python -m labbox.metadata.cli demo

`extract` prints the per-field review state member A's card renders, and --json
writes the same index shape as task 3.2 so search keeps working on it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from labbox.metadata.review import apply_review
from labbox.parsing import PaperStore, parse_pdf_file, parse_pasted_text
from labbox.parsing.models import ProcessingStatus, async_response

from .errors import MetadataError
from .extractor import extract_from_parse_result, extract_from_store
from .models import METADATA_FIELDS, MetadataResult, is_empty_value

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"

_STATUS_MARK = {
    ProcessingStatus.COMPLETED: "OK  ",
    ProcessingStatus.PARTIAL: "WARN",
    ProcessingStatus.FAILED: "FAIL",
}


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _short(value: Any, limit: int = 72) -> str:
    if value is None:
        return "null"
    if isinstance(value, list):
        value = "; ".join(str(item) for item in value) or "[]"
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit] + "..."


def _print_report(result: MetadataResult) -> None:
    print(f"processing_status: {result.status.value}")
    if result.failed:
        error = result.error
        print(f"error.code      : {error.code}")
        print(f"error.message   : {error.message}")
        print(f"error.retryable : {str(error.retryable).lower()}")
        if error.details:
            print(f"error.details   : {_dump(error.details)}")
        return

    paper = result.paper
    fields = result.to_report()["fields"]
    # The paper object is the contract surface, so show its live state: a field
    # confirmed in this same run must not come back as `pending`.
    states = {
        item["field"]: paper.metadata_review.get(item["field"], item["review_status"])
        for item in fields
    }
    buckets = {"extracted": [], "needs_review": [], "missing": []}
    for item in fields:
        if is_empty_value(item["value"]):
            buckets["missing"].append(item["field"])
        elif states[item["field"]] == "needs_review":
            buckets["needs_review"].append(item["field"])
        else:
            buckets["extracted"].append(item["field"])
    print(f"paper_id        : {paper.id}")
    print(f"box_id          : {paper.box_id}")
    print(
        "元信息           : "
        f"已提取 {len(buckets['extracted'])} 项 · "
        f"待核对 {len(buckets['needs_review'])} 项 · "
        f"缺失 {len(buckets['missing'])} 项"
    )
    print(f"新增出处         : {len(result.new_span_ids)} 条（共 {len(result.spans)} 条 EvidenceSpan）")
    print("-" * 78)
    for item in fields:
        evidence = ",".join(item["evidence_ids"][:1]) or "-"
        print(
            f"  {item['label']:<6s} {item['field']:<11s} "
            f"{states[item['field']]:<12s} {item['origin']:<12s} "
            f"出处={evidence[:8]}  {_short(item['value'])}"
        )
        if item["note"]:
            print(f"        ↳ {item['note']}")
    if result.warnings:
        print("-" * 78)
        print("warnings:")
        for warning in result.warnings:
            print(f"  - {warning}")


def _load_store(index_path: Path) -> PaperStore:
    if not index_path.is_file():
        raise SystemExit(f"找不到索引：{index_path}（请先用 labbox-parse parse --json 生成）")
    return PaperStore.load(json.loads(index_path.read_text(encoding="utf-8")))


def command_extract(args: argparse.Namespace) -> int:
    box_id = args.box_id
    store = PaperStore()

    if args.index:
        if not args.paper_id:
            print("使用 --index 时需要同时给出 --paper-id。", file=sys.stderr)
            return 2
        store = _load_store(Path(args.index))
        result = extract_from_store(
            store, args.paper_id, doi=args.doi, source_url=args.source_url
        )
    else:
        if args.pdf:
            path = Path(args.pdf)
            if not path.is_file():
                print(f"找不到文件：{args.pdf}", file=sys.stderr)
                return 2
            parsed = parse_pdf_file(path, box_id=box_id, source_url=args.source_url, doi=args.doi)
        else:
            raw = (
                Path(args.text_file).read_text(encoding="utf-8")
                if args.text_file
                else (args.text or sys.stdin.read())
            )
            parsed = parse_pasted_text(raw, box_id=box_id, source_url=args.source_url, doi=args.doi)
        result = extract_from_parse_result(
            parsed, doi=args.doi, source_url=args.source_url
        )
        if not parsed.failed:
            store.add(parsed)
            if result.new_span_ids:
                fresh = set(result.new_span_ids)
                store.append_spans(
                    parsed.paper.id, [span for span in result.spans if span.id in fresh]
                )

    if args.confirm and not result.failed:
        fields = [name.strip() for name in args.confirm.split(",") if name.strip()]
        updated = apply_review(result.paper, {name: "confirmed" for name in fields})
        print(f"已按用户确认写入：{', '.join(updated) or '（无）'}")

    _print_report(result)

    if args.json:
        if result.failed:
            print("元信息提取失败，未写出索引。", file=sys.stderr)
            return 1
        Path(args.json).write_text(_dump(store.export()), encoding="utf-8")
        print(f"index written   : {args.json}")
    if args.response:
        Path(args.response).write_text(_dump(async_response(result)), encoding="utf-8")
        print(f"response written  : {args.response}")
    return 0 if not result.failed else 1


CASES: list[tuple[str, dict[str, Any]]] = [
    ("首页信息完整的 PDF", {"pdf": "synthetic_meta_rich.pdf", "source_url": "https://example.org/watres/121045"}),
    ("多任务合成的常规 PDF", {"pdf": "synthetic_paper.pdf"}),
    ("年份与署名有歧义", {"pdf": "synthetic_meta_ambiguous.pdf"}),
    ("粘贴英文正文", {"text_file": "synthetic_pasted_text.txt"}),
    ("粘贴中文正文", {"text_file": "synthetic_pasted_zh.txt"}),
    ("扫描件（无文本层）", {"pdf": "synthetic_scanned.pdf"}),
]


def command_demo(args: argparse.Namespace) -> int:
    print("=" * 78)
    print("研盒 LabBox 任务 3.3 元信息提取演示（样例均为脚本合成，非真实论文）")
    print("=" * 78)
    for label, case in CASES:
        path = SAMPLES / case.get("pdf", case.get("text_file", ""))
        if "pdf" in case:
            parsed = parse_pdf_file(
                path, box_id=args.box_id, source_url=case.get("source_url")
            )
        else:
            parsed = parse_pasted_text(
                path.read_text(encoding="utf-8"), box_id=args.box_id
            )
        result = extract_from_parse_result(
            parsed, source_url=case.get("source_url")
        )
        summary = result.summary
        mark = _STATUS_MARK[result.status]
        detail = (
            f"error={result.error.code}"
            if result.failed
            else f"已提取={len(summary['extracted'])} 待核对={len(summary['needs_review'])} "
            f"缺失={len(summary['missing'])}"
        )
        print(f"[{mark}] {label:18s} status={result.status.value:9s} {detail}")
        if not result.failed:
            unresolved = [name for name in METADATA_FIELDS if name not in summary["extracted"]]
            if unresolved:
                print(f"        待处理字段：{', '.join(unresolved)}")

    print()
    print("-" * 78)
    print("在完整样例上演示用户确认（pending → confirmed）：")
    parsed = parse_pdf_file(SAMPLES / "synthetic_meta_rich.pdf", box_id=args.box_id)
    result = extract_from_parse_result(
        parsed, source_url="https://example.org/watres/121045"
    )
    report_before = {item["field"]: item["review_status"] for item in result.to_report()["fields"]}
    print(f"  确认前：{_dump(report_before)}")
    updated = apply_review(
        result.paper,
        {"year": "confirmed", "doi": "confirmed", "source_url": "confirmed"},
        values={"year": 2024},
    )
    print(f"  用户确认后写回：{', '.join(updated)}（year 采用用户确认值 {result.paper.year}）")
    print(f"  尚未确认：{', '.join(_unresolved(result.paper)) or '（无）'}")
    return 0


def _unresolved(paper) -> list[str]:
    from .review import unresolved_fields

    return unresolved_fields(paper)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-metadata",
        description="LabBox 论文元信息提取（任务 3.3）：标题／作者／年份／摘要／关键词／DOI／来源链接",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    extract_cmd = sub.add_parser("extract", help="从 PDF、粘贴正文或已保存索引提取元信息")
    extract_cmd.add_argument("--pdf", help="PDF 文件路径")
    extract_cmd.add_argument("--text", help="直接粘贴的正文")
    extract_cmd.add_argument("--text-file", help="包含粘贴正文的文本文件")
    extract_cmd.add_argument("--index", help="任务 3.2 生成的索引，对已入库论文重新提取")
    extract_cmd.add_argument("--paper-id", help="配合 --index 使用")
    extract_cmd.add_argument("--box-id", default="box-demo")
    extract_cmd.add_argument("--doi", help="导入时已知的 DOI")
    extract_cmd.add_argument("--source-url", help="导入时已知的来源链接")
    extract_cmd.add_argument("--confirm", help="逗号分隔的字段名，模拟用户确认后写为 confirmed")
    extract_cmd.add_argument("--json", help="把更新后的索引写入该文件")
    extract_cmd.add_argument("--response", help="把统一响应 JSON 写入该文件")
    extract_cmd.set_defaults(func=command_extract)

    demo_cmd = sub.add_parser("demo", help="跑一遍全部样例并演示确认流程")
    demo_cmd.add_argument("--box-id", default="box-demo")
    demo_cmd.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except MetadataError as exc:
        print(f"元信息处理失败：{exc.code} {exc.message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
