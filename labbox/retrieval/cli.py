"""Command line demo for task 4.2: search one box and get traceable sources back.

    python -m labbox.retrieval.cli demo
    python -m labbox.retrieval.cli query --index demo.json --box-id demo-a --query "平衡吸附量"
    python -m labbox.retrieval.cli query --index demo.json --box-id demo-a --query "平衡吸附量" \
        --min-relevance 0.45 --limit 5 --json hits.json

`demo` runs every acceptance case the task brief names: a question that finds all
three source types, a question with no relevant material, a question that belongs
to another box, the effect of the relevance floor, a partial index outage, and a
refused box scope. All material is synthesised in `samples/` — no real paper is
quoted, so the numbers shown are the fixtures' own.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from labbox.boxscope.registry import BoxRegistry
from labbox.experiments.extract import extract_experiment
from labbox.experiments.store import ExperimentStore
from labbox.notes import NoteStore, new_note
from labbox.parsing import PaperStore, parse_pasted_text, parse_pdf_file
from labbox.retrieval import RetrievalConfig, retrieve

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"

BOX_A = "demo-a"
BOX_B = "demo-b"
OWNER = "demo-researcher"

PAPER_B = """聚氯化铁调理城市污泥的脱水性能研究

摘要：以聚氯化铁为调理剂，考察投加量对污泥比阻与毛细吸水时间的影响。

1 方法
取浓缩污泥 200 mL，加入聚氯化铁后快速搅拌 2 分钟，再慢速搅拌 10 分钟。

2 结果
投加量为 20 mg/g 时毛细吸水时间降至 18 s，比阻下降约 60%。
"""


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _print_result(label: str, result: Any) -> None:
    print(f"\n{label}")
    print(f"  processing_status : {result.status.value}")
    print(f"  has_evidence      : {str(result.has_sufficient_evidence).lower()}")
    print(f"  box_id            : {result.box_id}")
    if result.error:
        print(f"  error.code        : {result.error.code}")
        print(f"  error.message     : {result.error.message}")
    if result.no_evidence_reason:
        print(f"  no_evidence_reason: {result.no_evidence_reason}")
    print(f"  counts            : {result.counts.get('scored', 0)} 条打分，"
          f"{result.counts.get('below_threshold', 0)} 条低于门槛，"
          f"{result.counts.get('returned', 0)} 条返回")
    for rank, item in enumerate(result.items, start=1):
        print(f"   {rank}. [{item.source_type}] {item.locator or '（无位置）'}"
              f"  relevance={item.relevance:.2f}  channel={item.match_channel}")
        print(f"      {item.snippet[:88]}")
        ids = item.evidence_ids
        if ids:
            print(f"      evidence_ids={len(ids)}  首条={ids[0][:8]}")
        refs = item.provenance.get("evidence_refs") or []
        if refs:
            field = item.provenance.get("field_key")
            print(f"      字段={field}  该字段引用 {len(refs)} 个片段，"
                  f"首个位置={refs[0].get('locator')}")
    for warning in result.warnings:
        print(f"  warning           : {warning}")


def build_corpus() -> tuple[PaperStore, ExperimentStore, NoteStore, BoxRegistry]:
    papers = PaperStore()
    papers.add(parse_pdf_file(SAMPLES / "synthetic_paper.pdf", box_id=BOX_A))
    papers.add(
        parse_pasted_text(
            (SAMPLES / "synthetic_pasted_zh.txt").read_text(encoding="utf-8"),
            box_id=BOX_A,
        )
    )
    papers.add(parse_pasted_text(PAPER_B, box_id=BOX_B))

    cards = ExperimentStore(papers=papers)
    paper = papers.papers(BOX_A)[0]
    card = extract_experiment(
        box_id=BOX_A,
        paper_id=paper.id,
        spans=papers.spans(BOX_A),
        name="亚甲基蓝吸附（演示卡片）",
    )
    cards.add(card)

    notes = NoteStore()
    notes.add(
        new_note(
            BOX_A,
            "复做 5 g/L 投加量那一组：拟二级拟合优度 0.99，与原文一致。\n\n"
            "下轮把转速固定为 100 rpm，只改初始浓度。",
            title="复做记录",
        )
    )
    notes.add(new_note(BOX_B, "聚氯化铁投加量 20 mg/g 时抽滤最快，注意记录比阻。", title="污泥实验"))

    registry = BoxRegistry()
    registry.create(name="演示课题 A", owner_user_id=OWNER, box_id=BOX_A)
    registry.create(name="演示课题 B", owner_user_id=OWNER, box_id=BOX_B)
    registry.create(name="他人的课题", owner_user_id="someone-else", box_id="demo-c")
    return papers, cards, notes, registry


def command_demo(args: argparse.Namespace) -> int:
    papers, cards, notes, registry = build_corpus()
    print("=" * 78)
    print("研盒 LabBox 任务 4.2 资料检索演示（全部为合成样例，不含真实论文）")
    print("=" * 78)
    print(f"盒子 {BOX_A}：论文 {len(papers.papers(BOX_A))} 篇 / 片段 "
          f"{len(papers.spans(BOX_A))} 条 / 卡片 {len(cards.list(BOX_A))} 张 / "
          f"笔记 {len(notes.list(BOX_A))} 条")
    print(f"盒子 {BOX_B}：论文 {len(papers.papers(BOX_B))} 篇 / 片段 "
          f"{len(papers.spans(BOX_B))} 条 / 笔记 {len(notes.list(BOX_B))} 条")

    def ask(question: str, *, box_id: str = BOX_A, config: Any = None) -> Any:
        return retrieve(
            box_id=box_id,
            question=question,
            papers=papers,
            cards=cards,
            notes=notes,
            user_id=args.user_id,
            registry=registry,
            config=config,
        )

    _print_result(
        "① 有结果：一个问题同时召回论文片段、实验卡片字段与笔记",
        ask("100 rpm 0.5 g/L"),
    )
    _print_result(
        "①b 中文问句：论文片段 + 笔记（卡片字段名是英文，靠它引用的片段命中）",
        ask("拟二级 拟合优度 平衡吸附量"),
    )
    _print_result(
        "② 无关问题：成功返回空结果（不是服务失败）",
        ask("放射性同位素 半衰期 中子散射 低温等离子体"),
    )
    _print_result(
        "③ 盒子隔离：B 盒的问题在 A 盒查不到",
        ask("聚氯化铁 毛细吸水时间 比阻"),
    )
    _print_result(
        "③b 同一问题在它自己的盒子里可以查到",
        ask("聚氯化铁 毛细吸水时间 比阻", box_id=BOX_B),
    )

    print("\n④ 门槛影响（问题：亚甲基蓝 平衡吸附量 拟合优度）：")
    for floor in (0.1, 0.25, 0.4, 0.55, 0.7):
        result = ask(
            "亚甲基蓝 平衡吸附量 拟合优度",
            config=RetrievalConfig(min_relevance=floor),
        )
        print(f"   min_relevance={floor:.2f} -> 返回 {len(result.items)} 条，"
              f"低于门槛 {result.counts.get('below_threshold', 0)} 条")

    class BrokenNotes:
        def list(self, box_id: str):
            raise RuntimeError("笔记索引桶不可读")

    partial = retrieve(
        box_id=BOX_A,
        question="亚甲基蓝 平衡吸附量",
        papers=papers,
        cards=cards,
        notes=BrokenNotes(),
        user_id=args.user_id,
        registry=registry,
    )
    _print_result("⑤ 部分索引不可用：partial + 明确的来源提示", partial)

    _print_result(
        "⑥ 盒子范围不合法：缺少 box 上下文",
        retrieve(
            box_id="",
            question="亚甲基蓝",
            papers=papers,
            cards=cards,
            notes=notes,
            user_id=args.user_id,
            registry=registry,
        ),
    )
    _print_result(
        "⑥b 盒子无权访问：与「不存在」同一个回答，不泄漏盒子是否存在",
        retrieve(
            box_id="demo-c",
            question="亚甲基蓝",
            papers=papers,
            cards=cards,
            notes=notes,
            user_id=args.user_id,
            registry=registry,
        ),
    )

    index_path = Path(args.index)
    index_path.write_text(_dump(papers.export()), encoding="utf-8")
    print(f"\n检索索引已写入 {index_path}（可用于 query 子命令）")
    return 0


def command_query(args: argparse.Namespace) -> int:
    index_path = Path(args.index)
    if not index_path.is_file():
        print(f"找不到检索索引：{args.index}（请先运行 demo，或使用 parsing 的 parse --json）",
              file=sys.stderr)
        return 2
    papers = PaperStore.load(json.loads(index_path.read_text(encoding="utf-8")))

    cards = None
    if args.cards:
        cards = ExperimentStore.load(
            json.loads(Path(args.cards).read_text(encoding="utf-8")), papers
        )
    notes = None
    if args.notes:
        notes = NoteStore.load(json.loads(Path(args.notes).read_text(encoding="utf-8")))

    result = retrieve(
        box_id=args.box_id,
        question=args.query,
        papers=papers,
        cards=cards,
        notes=notes,
        config={
            "min_relevance": args.min_relevance,
            "limit": args.limit,
            "sources": [name for name, given in (
                ("paper_span", True),
                ("experiment_card", cards is not None),
                ("note", notes is not None),
            ) if given],
        },
    )
    _print_result(f"问题：{args.query}", result)
    if result.failed:
        return 1
    if args.json:
        Path(args.json).write_text(_dump(result.to_payload()) + "\n", encoding="utf-8")
        print(f"\n结果已写入 {args.json}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-retrieve",
        description="LabBox 资料检索（任务 4.2）：在一个课题盒子内检索论文片段、实验卡片字段与笔记",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="跑一遍全部验收场景并写出示例索引")
    demo.add_argument("--user-id", default=OWNER)
    demo.add_argument("--index", default="retrieval-demo-index.json")
    demo.set_defaults(func=command_demo)

    query = sub.add_parser("query", help="在一个盒子里检索一个问题")
    query.add_argument("--index", required=True, help="PaperStore.export() 生成的 JSON")
    query.add_argument("--box-id", required=True)
    query.add_argument("--query", required=True)
    query.add_argument(
        "--min-relevance",
        type=float,
        default=RetrievalConfig().min_relevance,
        help="相关度门槛（0-1 排序分，不是概率）；默认 0.30",
    )
    query.add_argument("--limit", type=int, default=RetrievalConfig().limit)
    query.add_argument("--cards", help="可选：ExperimentStore.export() 生成的 JSON")
    query.add_argument("--notes", help="可选：NoteStore.export() 生成的 JSON")
    query.add_argument("--json", help="把结果 data 写入该 JSON 文件")
    query.set_defaults(func=command_query)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
