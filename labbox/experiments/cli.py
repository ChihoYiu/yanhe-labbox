"""Command line demo for task 3.7: card, citation click-through, reading view.

Everything runs from one JSON document written by `extract`, so a reviewer can
re-open the same cards and citations without re-parsing:

    python -m labbox.experiments.cli extract --pdf samples/synthetic_paper.pdf --box-id box-demo --out demo.json
    python -m labbox.experiments.cli card  --index demo.json --box-id box-demo
    python -m labbox.experiments.cli cite  --index demo.json --box-id box-demo --field conditions[0]
    python -m labbox.experiments.cli reader --index demo.json --box-id box-demo --paper-id <id>
    python -m labbox.experiments.cli demo

`card`, `reader` and `cite` emit the view-model JSON when `--json` is given: that
payload, not HTML, is member A's rendering contract.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from labbox.extraction.models import ExperimentInfo, experiment_from_dict
from labbox.parsing.errors import ParseError
from labbox.parsing.parser import parse_pdf_file, parse_pasted_text
from labbox.parsing.store import PaperStore, StoreError

from .card import ExperimentCard, build_cards
from .extract import extract_experiment
from .provenance import RECORD_KEY, FieldEvidence
from .reader import build_reader, merge_notes
from .store import ExperimentStore, ExperimentStoreError

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"

DOC_VERSION = "1.0"


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _write(path: str | None, payload: Any) -> None:
    if path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_dump(payload), encoding="utf-8")
        print(f"已写入 {path}")


# ---------------------------------------------------------------- the document


def save_document(
    papers: PaperStore, experiments: list[ExperimentInfo], box_ids: list[str]
) -> dict[str, Any]:
    """Parsed papers and the cards built from them, in one re-loadable file.

    `experiments` sits next to the paper payload rather than inside it: the parser's
    export is task 3.2's format and stays untouched.
    """

    return {
        "schema_version": DOC_VERSION,
        "box_ids": box_ids,
        **papers.export(),
        "experiments": [item.to_dict() for item in experiments],
    }


def load_document(path: str) -> tuple[PaperStore, ExperimentStore]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    papers = PaperStore.load(payload)
    cards = ExperimentStore.load({"experiments": payload.get("experiments", [])}, papers)
    return papers, cards


def _one_experiment(cards: ExperimentStore, box_id: str, experiment_id: str | None) -> ExperimentInfo:
    if experiment_id:
        return cards.require(experiment_id, box_id)
    found = cards.list(box_id)
    if not found:
        raise ExperimentStoreError(f"盒子 {box_id} 中没有实验卡片")
    if len(found) > 1:
        ids = "、".join(item.id for item in found)
        raise ExperimentStoreError(f"盒子 {box_id} 有 {len(found)} 张卡片，请用 --experiment-id 指定：{ids}")
    return found[0]


# ------------------------------------------------------------------ commands


def command_extract(args: argparse.Namespace) -> int:
    papers = PaperStore()
    if args.pdf:
        result = parse_pdf_file(Path(args.pdf), box_id=args.box_id)
    elif args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
        result = parse_pasted_text(text, box_id=args.box_id)
    elif args.text:
        result = parse_pasted_text(args.text, box_id=args.box_id)
    else:
        print("extract 需要 --pdf、--text-file 或 --text 之一", file=sys.stderr)
        return 2
    if result.failed and result.error:
        print(f"解析失败：{result.error.code} {result.error.message}", file=sys.stderr)
        return 2
    papers.add(result)

    experiment = extract_experiment(
        box_id=args.box_id,
        paper_id=result.paper.id,
        spans=papers.spans(args.box_id),
    )
    cards = ExperimentStore(papers=papers)
    cards.add(experiment)
    document = save_document(papers, [experiment], [args.box_id])
    _write(args.out, document)

    card = build_cards(papers, [experiment])[0]
    _print_card(card)
    print(f"\npaper_id={result.paper.id}")
    print(f"experiment_id={experiment.id}")
    return 0


def command_card(args: argparse.Namespace) -> int:
    papers, cards = load_document(args.index)
    experiment = _one_experiment(cards, args.box_id, args.experiment_id)
    card = build_cards(papers, [experiment])[0]
    if args.json:
        _write(args.json, card.to_dict())
    else:
        _print_card(card)
    return 0


def command_cite(args: argparse.Namespace) -> int:
    """What a "查看依据" click does, printed instead of rendered."""

    papers, cards = load_document(args.index)
    experiment = _one_experiment(cards, args.box_id, args.experiment_id)
    card = build_cards(papers, [experiment])[0]
    field_key = RECORD_KEY if args.field == "record" else args.field
    evidence = _evidence_of(card, field_key)
    if evidence is None:
        known = ", ".join(
            item.field_key for item in card.values if item.field_key
        )
        print(f"卡片上没有字段 {args.field}；可用：{known}", file=sys.stderr)
        return 2

    payload = {"experiment_id": experiment.id, "field_key": field_key, **evidence.to_dict()}
    if args.json:
        _write(args.json, payload)
    _print_evidence(experiment, card, field_key, evidence)
    return 0 if evidence.is_citable else 1


def command_reader(args: argparse.Namespace) -> int:
    papers, cards = load_document(args.index)
    box_cards = cards.list(args.box_id, paper_id=args.paper_id)
    if not box_cards:
        raise ExperimentStoreError(f"盒子 {args.box_id} 中没有该论文的实验卡片")
    paper_id = args.paper_id or box_cards[0].paper_id
    if not paper_id:
        raise ExperimentStoreError("卡片没有 paper_id，无法确定阅读视图对应的论文")

    notes = merge_notes(card.notes() for card in build_cards(papers, box_cards))
    document = build_reader(papers, box_id=args.box_id, paper_id=paper_id, notes=notes)
    if args.json:
        _write(args.json, document.to_dict())
        return 0

    print(f"阅读视图：{document.paper_title}")
    print(f"{'页码可用' if document.has_page_numbers else '无页码（按段落定位）'}，"
          f"片段 {len(document.blocks)} 条，被卡片引用 {len(document.cited_blocks())} 条")
    for page in document.pages:
        print(f"\n—— {page.title} ——")
        for block in page.blocks:
            mark = "*" if block.is_cited else " "
            print(f" [{mark}] {block.anchor}  {block.text[:78]}")
            for note in block.notes:
                print(f"      支撑卡片字段：{note.summary}（{note.field_key}）")
    return 0


def command_demo(args: argparse.Namespace) -> int:
    print("=" * 78)
    print("研盒 LabBox 任务 3.7 演示：实验卡片、字段出处定位与阅读视图")
    print("样例论文均为 tools/make_samples.py 合成，不是真实发表文献")
    print("=" * 78)

    papers = PaperStore()
    en = parse_pdf_file(SAMPLES / "synthetic_paper.pdf", box_id="box-en")
    zh = parse_pasted_text(
        (SAMPLES / "synthetic_pasted_zh.txt").read_text(encoding="utf-8"), box_id="box-zh"
    )
    papers.add(en)
    papers.add(zh)

    experiments = [
        extract_experiment(box_id="box-en", paper_id=en.paper.id, spans=papers.spans("box-en")),
        extract_experiment(box_id="box-zh", paper_id=zh.paper.id, spans=papers.spans("box-zh")),
    ]
    cards = ExperimentStore(papers=papers)
    for experiment in experiments:
        cards.add(experiment)
    _write(args.out, save_document(papers, experiments, ["box-en", "box-zh"]))

    for experiment in experiments:
        print("\n" + "-" * 78)
        _print_card(build_cards(papers, [experiment])[0])

    print("\n" + "-" * 78)
    print("点击字段出处的效果（任务要求：跳转论文并定位片段）")
    for experiment, field in ((experiments[0], "conditions[0]"), (experiments[0], "results[0]"),
                              (experiments[1], "research_object"), (experiments[1], "conditions[0]")):
        card = build_cards(papers, [experiment])[0]
        evidence = _evidence_of(card, field)
        print(f"\n[{experiment.box_id}] {field}")
        _print_evidence(experiment, card, field, evidence)

    print("\n" + "-" * 78)
    print("无有效出处时的表现：卡片不生成可点击链接")
    card = build_cards(papers, [experiments[0]])[0]
    uncitable = [item for item in card.values if not (item.evidence and item.evidence.is_citable)]
    print(f"  卡片共 {len(card.values)} 行，其中 {len(uncitable)} 行没有可点击出处：")
    for item in uncitable:
        print(f"    {item.section_title}·{item.label} = {item.display}"
              f"（field_key={item.field_key}，evidence={item.evidence is not None}）")

    print("\n" + "-" * 78)
    print("课题盒子隔离：让 box-en 的卡片引用一条只属于 box-zh 的片段")
    smuggled = experiment_from_dict(experiments[0].to_dict())
    smuggled.id = "cross-box-probe"
    foreign = papers.spans("box-zh", paper_id=zh.paper.id)[0].id
    smuggled.conditions[0].evidence_ids = [foreign]
    probe = build_cards(papers, [smuggled])[0]
    evidence = _evidence_of(probe, "conditions[0]")
    _print_evidence(smuggled, probe, "conditions[0]", evidence)
    try:
        cards.require(experiments[0].id, "box-zh")
        print("  越权读取卡片：成功（不应发生）")
    except ExperimentStoreError as exc:
        print(f"  在 box-zh 读取 box-en 的卡片被拒绝：{exc}")

    print("\n" + "-" * 78)
    print("阅读视图（box-en，页码来自 PDF；box-zh 见 --json 导出）")
    notes = merge_notes(c.notes() for c in build_cards(papers, [experiments[0]]))
    reader = build_reader(papers, box_id="box-en", paper_id=en.paper.id, notes=notes)
    print(f"  页码可用：{reader.has_page_numbers}；片段 {len(reader.blocks)} 条，"
          f"被引用 {len(reader.cited_blocks())} 条；证据面板 {len(reader.panels)} 条")
    for block in reader.cited_blocks()[:3]:
        print(f"  · {block.position_label} #{block.anchor}")
        print(f"    {block.text[:74]}")
        print(f"    支撑：{'、'.join(note.summary for note in block.notes)}")
    return 0


# ------------------------------------------------------------------- printing


def _evidence_of(card: ExperimentCard, field_key: str) -> FieldEvidence | None:
    for item in card.values:
        if item.field_key == field_key:
            return item.evidence
    if field_key == RECORD_KEY:
        return card.record_evidence
    return None


def _print_card(card: ExperimentCard) -> None:
    print(f"\n实验卡片：{card.title}")
    print(f"  来源论文：{card.paper_title_label}")
    print(f"  记录核对状态：{card.review_label()}；记录级出处：{card.record_evidence.state_label}")
    for warning in card.warnings:
        print(f"  提示：{warning}")
    for section in card.sections:
        print(f"  【{section.title}】")
        for item in section.values:
            link = "查看依据 → " + item.evidence.refs[0].url if item.evidence and item.evidence.is_citable else "暂无出处"
            extra = f"｜{item.role_text}" if item.role_text else ""
            print(f"    {item.label:<12s} {item.value_display:<34s} {item.review_text}{extra}")
            if item.field_key:
                print(f"      {item.field_key:<18s} {link}")
            else:
                print("      （论文未报告，无可点击出处）")


def _print_evidence(
    experiment: ExperimentInfo, card: ExperimentCard, field_key: str, evidence: FieldEvidence
) -> None:
    row = next((item for item in card.values if item.field_key == field_key), None)
    label = row.label if row else "整条记录"
    value = row.value_display if row else f"{len(experiment.evidence_ids)} 个片段"
    print(f"  字段：{label} = {value}")
    print(f"  状态：{evidence.state_label}（{evidence.status}）")
    if evidence.note:
        print(f"  原因：{evidence.note}")
    for ref in evidence.refs:
        print(f"  论文：{ref.title_label}")
        print(f"  位置：{ref.locator.label}（kind={ref.locator.position_kind}, has_page={ref.locator.has_page}）")
        print(f"  原文：{ref.text[:110]}")
        print(f"  链接：{ref.url}")
        print(f"  面板：{ref.panel_url}")


# --------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-experiment",
        description="LabBox 实验卡片与引用定位（任务 3.7）：卡片视图模型、字段出处跳转、阅读视图",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    extract_cmd = sub.add_parser("extract", help="解析论文并生成卡片记录")
    extract_cmd.add_argument("--pdf", help="PDF 文件路径")
    extract_cmd.add_argument("--text", help="粘贴的正文")
    extract_cmd.add_argument("--text-file", help="包含粘贴正文的文本文件")
    extract_cmd.add_argument("--box-id", required=True)
    extract_cmd.add_argument("--out", help="写出可复查的 JSON 文档")
    extract_cmd.set_defaults(func=command_extract)

    card_cmd = sub.add_parser("card", help="打印一张实验卡片")
    card_cmd.add_argument("--index", required=True, help="extract --out 生成的文档")
    card_cmd.add_argument("--box-id", required=True)
    card_cmd.add_argument("--experiment-id")
    card_cmd.add_argument("--json", help="把卡片视图模型写入 JSON 文件")
    card_cmd.set_defaults(func=command_card)

    cite_cmd = sub.add_parser("cite", help="演示一次“查看依据”点击定位到什么")
    cite_cmd.add_argument("--index", required=True)
    cite_cmd.add_argument("--box-id", required=True)
    cite_cmd.add_argument("--experiment-id")
    cite_cmd.add_argument("--field", required=True,
                          help="conditions[0] / results[1] / research_object / limitations[0] / record")
    cite_cmd.add_argument("--json")
    cite_cmd.set_defaults(func=command_cite)

    reader_cmd = sub.add_parser("reader", help="输出论文阅读视图与证据面板")
    reader_cmd.add_argument("--index", required=True)
    reader_cmd.add_argument("--box-id", required=True)
    reader_cmd.add_argument("--paper-id")
    reader_cmd.add_argument("--json")
    reader_cmd.set_defaults(func=command_reader)

    demo_cmd = sub.add_parser("demo", help="两份合成样例的端到端演示")
    demo_cmd.add_argument("--out", help="把演示文档写入 JSON 文件")
    demo_cmd.set_defaults(func=command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to GBK
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ParseError as exc:
        print(f"解析失败：{exc.code} {exc.message}", file=sys.stderr)
        return 2
    except (ExperimentStoreError, StoreError) as exc:
        print(f"记录不可用：{exc}", file=sys.stderr)
        return 2
    except LookupError as exc:
        print(f"找不到对象：{exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"文档 {getattr(args, 'index', '?')} 不是有效的 JSON：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已中断", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
