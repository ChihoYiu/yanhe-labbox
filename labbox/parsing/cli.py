"""Command line demo for task 3.2: parse a paper, then search inside its box.

    python -m labbox.parsing.cli parse --pdf samples/synthetic_paper.pdf --box-id demo --json demo.json
    python -m labbox.parsing.cli search --index demo.json --box-id demo --query "pseudo-second-order"
    python -m labbox.parsing.cli demo
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from labbox.boxscope.errors import BoxScopeError

from .errors import ParseError
from .models import ParseResult, ProcessingStatus
from .parser import parse_pdf_bytes, parse_pdf_file, parse_pasted_text
from .search import search_box
from .store import PaperStore, StoreError

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _print_summary(result: ParseResult) -> None:
    status = result.status.value
    print(f"processing_status: {status}")
    if result.failed:
        error = result.error
        print(f"error.code      : {error.code}")
        print(f"error.message   : {error.message}")
        print(f"error.retryable : {str(error.retryable).lower()}")
        print(f"error.details   : {_dump(error.details)}")
        return
    paper = result.paper
    print(f"paper_id        : {paper.id}")
    print(f"box_id          : {paper.box_id}")
    print(f"title           : {paper.title if paper.title else 'null'}")
    print(f"abstract        : {_preview(paper.abstract)}")
    print(f"language        : {paper.language if paper.language else 'null'}")
    print(f"doi             : {paper.doi if paper.doi else 'null'}")
    print(f"spans           : {len(result.spans)}")
    print(f"warnings        : {len(result.warnings)}")
    for warning in result.warnings:
        print(f"  - {warning}")
    pages = sorted({span.page_start for span in result.spans if span.page_start})
    if pages:
        print(f"pages with text : {', '.join(str(page) for page in pages)}")


def _preview(text: str | None, limit: int = 90) -> str:
    if not text:
        return "null"
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= limit else one_line[:limit] + "..."


def command_parse(args: argparse.Namespace) -> int:
    box_id = args.box_id
    if args.pdf:
        path = Path(args.pdf)
        if not path.is_file():
            print(f"找不到文件：{args.pdf}", file=sys.stderr)
            return 2
        result = parse_pdf_bytes(
            path.read_bytes(), box_id=box_id, file_name=path.name, file_ref=path.name
        )
    else:
        if args.text_file:
            raw = Path(args.text_file).read_text(encoding="utf-8")
        elif args.text:
            raw = args.text
        else:
            raw = sys.stdin.read()
        result = parse_pasted_text(raw, box_id=box_id)

    _print_summary(result)
    if args.json:
        if result.failed:
            print("解析失败，未生成检索索引。", file=sys.stderr)
            return 1
        store = PaperStore()
        store.add(result)
        Path(args.json).write_text(_dump(store.export()), encoding="utf-8")
        print(f"index written   : {args.json}")
    return 0 if not result.failed else 1


def command_search(args: argparse.Namespace) -> int:
    index_path = Path(args.index)
    if not index_path.is_file():
        print(f"找不到检索索引：{args.index}（请先用 parse --json 生成）", file=sys.stderr)
        return 2
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    store = PaperStore.load(payload)

    hits = search_box(
        store, box_id=args.box_id, query=args.query, paper_id=args.paper_id, limit=args.limit
    )
    if not hits:
        print(f"盒内没有匹配「{args.query}」的正文片段。")
        return 1

    print(f"命中 {len(hits)} 条（box_id={args.box_id}）")
    for rank, hit in enumerate(hits, start=1):
        title = hit.paper_title if hit.paper_title else "（标题未知）"
        print(f"\n{rank}. [{hit.locator}] {title}")
        if hit.section:
            print(f"   章节：{hit.section}")
        print(f"   evidence_id={hit.evidence_id}")
        print(f"   {hit.snippet}")
    if args.json:
        Path(args.json).write_text(
            _dump([hit.to_dict() for hit in hits]) + "\n", encoding="utf-8"
        )
    return 0


def command_demo(args: argparse.Namespace) -> int:
    store = PaperStore()
    cases = [
        ("可搜索 PDF（合成样例）", parse_pdf_file(SAMPLES / "synthetic_paper.pdf", box_id=args.box_id)),
        (
            "粘贴中文正文（合成样例）",
            parse_pasted_text(
                (SAMPLES / "synthetic_pasted_zh.txt").read_text(encoding="utf-8"),
                box_id=args.box_id,
            ),
        ),
        ("扫描件 PDF（无文本层）", parse_pdf_file(SAMPLES / "synthetic_scanned.pdf", box_id=args.box_id)),
        ("加密 PDF", parse_pdf_file(SAMPLES / "synthetic_encrypted.pdf", box_id=args.box_id)),
        ("损坏 PDF", parse_pdf_file(SAMPLES / "synthetic_corrupt.pdf", box_id=args.box_id)),
        ("空文件", parse_pdf_file(SAMPLES / "synthetic_empty.pdf", box_id=args.box_id)),
        ("非 PDF 文件", parse_pdf_file(SAMPLES / "synthetic_notes.docx", box_id=args.box_id)),
    ]

    print("=" * 78)
    print("研盒 LabBox 任务 3.2 解析演示（所有样例均为脚本合成，非真实论文）")
    print("=" * 78)
    for label, result in cases:
        mark = {
            ProcessingStatus.COMPLETED: "OK  ",
            ProcessingStatus.PARTIAL: "WARN",
            ProcessingStatus.FAILED: "FAIL",
        }[result.status]
        detail = (
            f"error={result.error.code}"
            if result.failed and result.error
            else f"spans={len(result.spans)} warnings={len(result.warnings)}"
        )
        print(f"[{mark}] {label:24s} status={result.status.value:9s} {detail}")
        if result.failed:
            print(f"        提示：{result.error.message}")
        else:
            store.add(result)

    print()
    print("-" * 78)
    print(f"已入库论文 {len(store)} 篇，证据片段 {len(store.spans(args.box_id))} 条")
    for query in ("pseudo-second-order", "吸附", "100 rpm"):
        hits = search_box(store, box_id=args.box_id, query=query, limit=3)
        print(f"\n检索「{query}」-> {len(hits)} 条命中")
        for hit in hits:
            title = hit.paper_title if hit.paper_title else "（标题未知）"
            print(f"  · {hit.locator} | {title[:48]} | evidence_id={hit.evidence_id[:8]}")
            print(f"    {hit.snippet[:110]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-parse", description="LabBox 论文解析（任务 3.2）：PDF / 粘贴文本 -> 证据片段 + 盒内检索"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    parse_cmd = sub.add_parser("parse", help="解析一个 PDF 或一段粘贴文本")
    parse_cmd.add_argument("--pdf", help="PDF 文件路径")
    parse_cmd.add_argument("--text", help="直接粘贴的正文")
    parse_cmd.add_argument("--text-file", help="包含粘贴正文的文本文件")
    parse_cmd.add_argument("--box-id", required=True, help="所属课题盒子 ID")
    parse_cmd.add_argument("--json", help="把统一响应写入该 JSON 文件（可作为检索索引）")
    parse_cmd.add_argument("--request-id", help="可选：外部请求 ID")
    parse_cmd.set_defaults(func=command_parse)

    search_cmd = sub.add_parser("search", help="在指定盒子内做关键词检索")
    search_cmd.add_argument("--index", required=True, help="parse --json 生成的文件")
    search_cmd.add_argument("--box-id", required=True)
    search_cmd.add_argument("--query", required=True)
    search_cmd.add_argument("--paper-id", help="限定单篇论文")
    search_cmd.add_argument("--limit", type=int, default=10)
    search_cmd.add_argument("--json", help="把命中结果写入 JSON 文件")
    search_cmd.set_defaults(func=command_search)

    demo_cmd = sub.add_parser("demo", help="跑一遍全部样例并演示检索")
    demo_cmd.add_argument("--box-id", default="box-demo")
    demo_cmd.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ParseError as exc:  # defensive: CLI must not dump tracebacks on bad input
        print(f"解析失败：{exc.code} {exc.message}", file=sys.stderr)
        return 2
    except StoreError as exc:
        print(f"索引不可用：{exc}", file=sys.stderr)
        return 2
    except BoxScopeError as exc:  # task 4.1: no box, no search
        print(f"{exc.message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
