"""Command line demo for task 4.1: 盒子资料隔离.

    python -m labbox.boxscope.cli demo
    python -m labbox.boxscope.cli search --index demo.json --box-id box-A --query "pseudo-second-order"
    python -m labbox.boxscope.cli audit --index demo.json --box-id box-A

`demo` walks the six acceptance scenarios with two boxes of synthetic material and
prints one line per check, so a reviewer can see the refusal rather than read the
test. Exit code is non-zero if any check fails.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from labbox.parsing.parser import parse_pdf_file, parse_pasted_text
from labbox.parsing.store import PaperStore

from .context import resolve_box_context
from .errors import BOX_ACCESS_DENIED, BOX_CONTEXT_REQUIRED, BoxScopeError
from .index import BoxIndex
from .material import BoxMaterial
from .models import Dataset
from .qa import BoxCache, BoxMemory, build_agent_context, check_answer_evidence
from .registry import BoxRegistry
from .retrieval import citations, search

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = REPO_ROOT / "samples"

# One marker string per box, invented for this demo: a query that matches the
# other box's marker must come back empty, which is the whole isolation rule in
# one line.
MARKER_A = "only-in-box-alpha-7f3d"
MARKER_B = "only-in-box-beta-9c1e"

USER = "researcher-1"
OTHER_USER = "researcher-2"


def _build_material() -> tuple[BoxMaterial, BoxRegistry, dict[str, str]]:
    """Two boxes of material, plus a third box the demo user may not read."""

    registry = BoxRegistry()
    registry.create(box_id="box-A", name="课题 A", owner_user_id=USER)
    registry.create(box_id="box-B", name="课题 B", owner_user_id=USER)
    registry.create(box_id="box-C", name="他人课题 C", owner_user_id=OTHER_USER)

    material = BoxMaterial()
    # A holds an English PDF, B a Chinese pasted manuscript: the same query is far
    # more "relevant" in one box than the other, which is what scenario 2 checks.
    paper_a = material.add_parsed_paper(
        _ctx("box-A", registry), parse_pdf_file(SAMPLES / "synthetic_paper.pdf", box_id="box-A")
    )
    paper_b = material.add_parsed_paper(
        _ctx("box-B", registry),
        parse_pasted_text(
            (SAMPLES / "synthetic_pasted_zh.txt").read_text(encoding="utf-8"), box_id="box-B"
        ),
    )
    material.create_note(_ctx("box-A", registry), content=f"{MARKER_A}：本条笔记只属于课题 A。", title="A 盒唯一标记")
    material.create_note(_ctx("box-B", registry), content=f"{MARKER_B}：本条笔记只属于课题 B。", title="B 盒唯一标记")
    material.add_dataset(
        _ctx("box-A", registry),
        Dataset(name="A 盒吸附动力学", box_id="box-A", file_name="kinetics.csv"),
    )
    ids = {
        "paper_a": paper_a.source_id,
        "paper_b": paper_b.source_id,
    }
    return material, registry, ids


def _ctx(box_id: str, registry: BoxRegistry | None = None):
    return resolve_box_context(box_id, user_id=USER, registry=registry)


class _Checks:
    """Collects pass/fail lines so `demo` can print a table and set the exit code."""

    def __init__(self) -> None:
        self.failed = 0
        self.total = 0

    def check(self, label: str, ok: bool, detail: str = "") -> None:
        self.total += 1
        self.failed += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] {label}")
        if detail:
            print(f"       {detail}")

    def error_code(self, label: str, call: Any, expected: str, detail: str = "") -> None:
        """Run a call that must be refused, and compare the code it answers with."""

        try:
            call()
        except BoxScopeError as exc:
            self.check(label, exc.code == expected, f"code={exc.code} message={exc.message}")
        except Exception as exc:  # noqa: BLE001 - any other failure is itself the finding
            self.check(label, False, f"unexpected {type(exc).__name__}: {exc}")
        else:
            self.check(label, False, detail or "请求没有被拒绝")


def command_demo(args: argparse.Namespace) -> int:
    material, registry, ids = _build_material()
    box_a = _ctx("box-A", registry)
    box_b = _ctx("box-B", registry)
    checks = _Checks()

    print("=" * 78)
    print("研盒 LabBox 任务 4.1 盒子资料隔离演示（两个课题盒子，均为合成材料）")
    print("=" * 78)

    # --- 场景 1 / 2: only this box's material is recalled --------------------
    hits_a = search(box_a, material.index, query=MARKER_B)
    hits_b = search(box_b, material.index, query=MARKER_A)
    checks.check("场景 1：在 A 盒检索 B 盒的唯一标记词，无命中", not hits_a, f"命中 {len(hits_a)} 条")
    checks.check("场景 1：在 B 盒检索 A 盒的唯一标记词，无命中", not hits_b, f"命中 {len(hits_b)} 条")
    pack_a = build_agent_context(box_a, material.index, MARKER_B)
    checks.check(
        "场景 1：Agent 上下文为空并说明本盒资料不足",
        not pack_a.has_evidence,
        f"status={pack_a.status}",
    )

    own_a = search(box_a, material.index, query=MARKER_A)
    foreign = [hit for hit in own_a if hit.box_id != "box-A"]
    checks.check(
        "场景 2：A 盒检索只返回 A 盒片段（B 盒同主题材料更相关也不召回）",
        bool(own_a) and not foreign,
        f"命中 {len(own_a)} 条，越界 {len(foreign)} 条",
    )
    topic = "吸附 去除率 动力学"
    ranked_b = search(box_b, material.index, query=topic, limit=3)
    ranked_a = search(box_a, material.index, query=topic, limit=3)
    checks.check(
        "场景 2：两盒查同一主题，结果集互不重叠",
        bool(ranked_a) and bool(ranked_b)
        and not ({h.evidence_id for h in ranked_a} & {h.evidence_id for h in ranked_b}),
        f"A={len(ranked_a)} 条，B={len(ranked_b)} 条",
    )
    checks.check(
        "场景 2：B 盒的中文资料明显更相关，也不会出现在 A 盒的结果里",
        ranked_b[0].score > ranked_a[0].score
        and all(hit.box_id == "box-A" for hit in ranked_a),
        f"A 盒最高分 {ranked_a[0].score:.1f} < B 盒最高分 {ranked_b[0].score:.1f}",
    )

    # --- 场景 3: a foreign id is refused, and says nothing about it ----------
    note_b = material.list_notes(box_b)[0]
    paper_b_id = ids["paper_b"]
    dataset_a = material.list_datasets(box_a)[0]
    checks.error_code(
        "场景 3：A 盒请求 B 盒论文 ID 被拒",
        lambda: material.get_paper(box_a, paper_b_id),
        "CROSS_BOX_REFERENCE",
    )
    checks.error_code(
        "场景 3：A 盒请求 B 盒笔记 ID 被拒",
        lambda: material.get_note(box_a, note_b.id),
        "CROSS_BOX_REFERENCE",
    )
    checks.error_code(
        "场景 3：A 盒请求不存在的笔记 ID，错误与越界完全一致",
        lambda: material.get_note(box_a, "note-that-never-existed"),
        "CROSS_BOX_REFERENCE",
    )
    leaked = json.dumps(
        {
            "paper": _safe(lambda: material.get_paper(box_a, paper_b_id)),
            "note": _safe(lambda: material.get_note(box_a, note_b.id)),
        },
        ensure_ascii=False,
    )
    checks.check(
        "场景 3：拒绝信息不含对方盒子的标题或正文",
        MARKER_B not in leaked and note_b.title not in leaked,
        f"响应片段：{leaked[:120]}",
    )
    span_b = material.list_spans(box_b)[0]
    checks.error_code(
        "场景 3：A 盒引用 B 盒 evidence_id，引用被丢弃",
        lambda: citations(box_a, material.index, [span_b.id]),
        "CROSS_BOX_REFERENCE",
    )
    kept, foreign_ids = check_answer_evidence(
        box_a, material.index, [own_a[0].evidence_id, span_b.id]
    )
    checks.check(
        "场景 3：答案证据逐条校验，越界条目剔除且保留盒内条目",
        len(kept) == 1 and len(foreign_ids) == 1,
        f"盒内 {len(kept)} 条，越界 {len(foreign_ids)} 条",
    )
    checks.check(
        "场景 3：本盒数据集可正常读取",
        material.get_dataset(box_a, dataset_a.id).id == dataset_a.id,
    )

    # --- 场景 4: no box, unknown box, no permission --------------------------
    checks.error_code(
        "场景 4：缺少 box_id 直接失败，不退回全库检索",
        lambda: resolve_box_context("", user_id=USER, registry=registry),
        BOX_CONTEXT_REQUIRED,
    )
    checks.error_code(
        "场景 4：盒子不存在时失败",
        lambda: resolve_box_context("box-nope", user_id=USER, registry=registry),
        BOX_ACCESS_DENIED,
    )
    checks.error_code(
        "场景 4：无权限访问他人盒子时失败，措辞与「不存在」一致",
        lambda: resolve_box_context("box-C", user_id=USER, registry=registry),
        BOX_ACCESS_DENIED,
    )
    checks.error_code(
        "场景 4：索引没有「读全部盒子」的入口，空 box_id 直接拒绝",
        lambda: material.index.records(""),
        BOX_CONTEXT_REQUIRED,
    )
    checks.check(
        "场景 4：本盒请求读不到其他盒子的任何索引记录",
        material.index.records("box-C") == [] and bool(material.index.records("box-A")),
        f"A 盒 {len(material.index.records('box-A'))} 条，B 盒 {len(material.index.records('box-B'))} 条",
    )
    counts = {box: material.index.count(box) for box in material.index.boxes()}
    checks.check("场景 4：索引按盒分区，读取一个分区不碰其他分区", set(counts) == {"box-A", "box-B"}, str(counts))

    # --- 场景 5: cache + memory are box-scoped ------------------------------
    cache, memory = BoxCache(), BoxMemory()
    key_a = cache.put(box_a, "box_qa", {"answer": "A 的结论"}, "吸附")
    cache.put(box_b, "box_qa", {"answer": "B 的结论"}, "吸附")
    checks.check(
        "场景 5：同一提问在不同盒子得到不同缓存键",
        key_a != cache.put(box_b, "box_qa", {"answer": "B 的结论"}, "吸附") and len(cache) == 2,
    )
    checks.check("场景 5：缓存键自带盒子前缀", ":box-A:" in key_a, key_a)
    memory.append(box_a, "session-1", "user", "A 盒的问题")
    memory.append(box_b, "session-1", "user", "B 盒的问题")
    turns_a = memory.turns(box_a, "session-1")
    turns_b = memory.turns(box_b, "session-1")
    checks.check(
        "场景 5：切换盒子后，前一个盒子的对话记忆不混入",
        [t["content"] for t in turns_a] == ["A 盒的问题"]
        and [t["content"] for t in turns_b] == ["B 盒的问题"],
        f"A={len(turns_a)} 轮，B={len(turns_b)} 轮（同一 session_id）",
    )
    checks.check(
        "场景 5：清空一个盒子的缓存不影响另一个盒子",
        cache.invalidate_box("box-A") == 1 and len(cache) == 1 and cache.boxes() == ["box-B"],
    )

    # --- 场景 6: every object and index chunk carries the right box ----------
    audit_a = material.audit(box_a)
    rows = [row for group in ("papers", "evidence_spans", "notes", "datasets", "index_records") for row in audit_a[group]]
    checks.check(
        "场景 6：论文／片段／笔记／数据集／索引分块的 box_id 全部可核对",
        bool(rows) and all(row["ok"] for row in rows),
        f"A 盒 {len(rows)} 条记录，其中 box_id 不符 {sum(1 for row in rows if not row['ok'])} 条",
    )

    legacy = _legacy_index(material)
    checks.check(
        "场景 6：缺少 box_id 的旧索引记录被隔离、标记为需重建且不再参与检索",
        legacy["needs_reindex"] and legacy["quarantined"] > 0 and legacy["served"] == 0,
        f"隔离 {legacy['quarantined']} 条，仍可用于检索 {legacy['served']} 条",
    )

    print()
    print("-" * 78)
    print(f"索引状态：{material.status()['status']}，共 {material.index.count()} 条记录")
    print(f"结果：{checks.total - checks.failed}/{checks.total} 项通过")
    return 1 if checks.failed else 0


def _safe(call: Any) -> dict[str, Any]:
    try:
        value = call()
    except BoxScopeError as exc:
        return {"error": exc.to_dict()}
    return {"value": repr(value)[:80]}


def _legacy_index(material: BoxMaterial) -> dict[str, int]:
    """Re-index a store written before box scoping: nothing may be guessed."""

    payload = material.index.export()
    orphan = dict(payload["records"][0])
    orphan["id"] = "legacy-record-1"
    orphan.pop("box_id", None)
    payload["records"] = [orphan]
    rebuilt = BoxIndex.load(payload)
    served = sum(len(rebuilt.records(box)) for box in rebuilt.boxes())
    return {"quarantined": len(rebuilt.quarantine), "served": served, "needs_reindex": rebuilt.needs_reindex}


def _load_material(index_path: str | None, store_path: str | None) -> BoxMaterial:
    material = BoxMaterial()
    if store_path:
        payload = json.loads(Path(store_path).read_text(encoding="utf-8"))
        material.store = PaperStore.load(payload)
        _index_store(material)
    if index_path:
        payload = json.loads(Path(index_path).read_text(encoding="utf-8"))
        material.index = BoxIndex.load(payload)
    return material


def _index_store(material: BoxMaterial) -> None:
    """Rebuild the retrieval index from a parsing store, one box at a time.

    The `box_id` comes from the paper the store already holds, never from the file
    name or the caller, so an index rebuilt from an old JSON still says which box
    its chunks belong to.
    """

    for box_id in material.store.box_ids():
        for paper in material.store.papers(box_id):
            material.index.add_paper(
                paper, material.store.spans(box_id, paper_id=paper.id)
            )


def command_index(args: argparse.Namespace) -> int:
    material = _load_material(None, args.store)
    payload = material.index.export()
    Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    status = material.index.status()
    print(f"已写入索引 {args.json}：{status['record_count']} 条记录，{status['box_count']} 个盒子")
    if status["quarantined_count"]:
        print(f"隔离 {status['quarantined_count']} 条记录，需要重新索引：", file=sys.stderr)
        for item in status["quarantined"]:
            print(f"  - {item['object_type']} {item['object_id']}：{item['reason_code']}", file=sys.stderr)
        return 1
    return 0


def command_search(args: argparse.Namespace) -> int:
    material = _load_material(args.index, args.store)
    context = resolve_box_context(args.box_id, user_id=args.user)
    hits = search(context, material.index, query=args.query, limit=args.limit)
    if not hits:
        print(f"盒内没有匹配「{args.query}」的资料（box_id={context.box_id}）。")
        return 1
    print(f"命中 {len(hits)} 条（box_id={context.box_id}）")
    for rank, hit in enumerate(hits, start=1):
        print(f"\n{rank}. [{hit.locator}] {hit.source_type} · {hit.source_title or '（无标题）'}")
        print(f"   evidence_id={hit.evidence_id}")
        print(f"   {hit.snippet}")
    return 0


def command_audit(args: argparse.Namespace) -> int:
    material = _load_material(args.index, args.store)
    context = resolve_box_context(args.box_id, user_id=args.user)
    report = material.audit(context)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    index_status = material.index.status()
    if index_status["status"] != "ok":
        print("索引需要重建：", json.dumps(index_status["quarantined"], ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labbox-boxscope",
        description="LabBox 盒子资料隔离（任务 4.1）：按课题盒子索引、检索与核对 box_id",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="跑一遍六个验收场景").set_defaults(func=command_demo)

    index_cmd = sub.add_parser("index", help="由论文索引 JSON 重建按盒分区的资料索引")
    index_cmd.add_argument("--store", required=True, help="parsing/cli.py --json 生成的文件")
    index_cmd.add_argument("--json", required=True, help="写出资料索引 JSON")
    index_cmd.set_defaults(func=command_index)

    search_cmd = sub.add_parser("search", help="在指定盒子内检索资料索引")
    search_cmd.add_argument("--index", help="boxscope export 生成的索引 JSON")
    search_cmd.add_argument("--store", help="parsing/cli.py --json 生成的论文索引")
    search_cmd.add_argument("--box-id", required=True)
    search_cmd.add_argument("--user", help="可选：以该用户身份校验盒子访问")
    search_cmd.add_argument("--query", required=True)
    search_cmd.add_argument("--limit", type=int, default=10)
    search_cmd.set_defaults(func=command_search)

    audit_cmd = sub.add_parser("audit", help="逐条核对盒子内材料与索引记录的 box_id")
    audit_cmd.add_argument("--index")
    audit_cmd.add_argument("--store")
    audit_cmd.add_argument("--box-id", required=True)
    audit_cmd.add_argument("--user")
    audit_cmd.set_defaults(func=command_audit)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BoxScopeError as exc:
        print(f"请求被拒绝：{exc.code} {exc.message}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"无法处理：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
