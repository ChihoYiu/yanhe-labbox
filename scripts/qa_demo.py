"""Demo: 任务 4.3 的四种结果，一条命令跑完。

    .venv/Scripts/python.exe scripts/qa_demo.py

没有模型、没有网络：`DevExtractiveClient` 只把检索到的原文句子摘出来，所以
"有依据" 场景里的每一句都能在引用原文中逐字找到。四种场景：

1. 有依据 + 来源冲突：两篇论文报告同一指标的数值不同，回答分别引用、不做裁决；
2. 证据不足：问题超出盒内资料，`completed` 但 `citations: []`，并明确说明；
3. 盒子隔离：另一个盒子的论文与笔记不会出现在本盒回答里；
4. 缺盒子上下文：拒绝生成回答，也不写记录。

注意：`dev_extractive` 是占位客户端，接入真实模型后同一流程才产生归纳性回答。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_samples  # noqa: E402
from labbox.experiments.store import ExperimentStore  # noqa: E402
from labbox.notes.models import new_note  # noqa: E402
from labbox.notes.store import NoteStore  # noqa: E402
from labbox.parsing import PaperStore, parse_pdf_bytes  # noqa: E402
from labbox.qa import DevExtractiveClient, GroundedAnswerService, QAStore  # noqa: E402

BOX = "box-demo-main"
OTHER = "box-demo-other"
QUESTION = "What is the equilibrium adsorption capacity of the biochar at pH 3, in mg/g?"


def _pdf(text: str) -> bytes:
    return make_samples.build_pdf([[(text, 10.0, False)]])


def build() -> tuple[PaperStore, NoteStore]:
    store = PaperStore()
    for name, text in (
        ("a.pdf", "Equilibrium adsorption capacity of the biochar reached 46.2 mg/g at pH 3 within 120 min."),
        ("b.pdf", "The equilibrium adsorption capacity of the modified biochar was 31.5 mg/g at pH 3 after 120 min of shaking."),
        ("foreign.pdf", "Equilibrium adsorption capacity of the biochar reached 999.9 mg/g at pH 3 within 120 min."),
    ):
        box = OTHER if name == "foreign.pdf" else BOX
        store.add(parse_pdf_bytes(_pdf(text), box_id=box, file_name=name))

    notes = NoteStore()
    notes.add(new_note(BOX, "备忘：这批生物炭的吸附实验都在 25 度下振荡 120 分钟完成。", title="实验条件备忘"))
    notes.add(new_note(OTHER, "另一个盒子的笔记：外来容量 888 mg/g。", title="外来笔记"))
    return store, notes


def show(label: str, result) -> None:
    record = result.record
    print(f"\n=== {label} ===")
    print("status:", result.status.value)
    if result.error is not None:
        print("error:", json.dumps(result.error.to_dict(), ensure_ascii=False))
        return
    print("answer:\n" + (record.answer or ""))
    print("citations:", len(record.citations))
    for citation in record.citations:
        ref = citation.source_ref
        where = f"{ref.label} · " if ref and ref.label else ""
        print(
            f"  - [{ref.source_type if ref else 'paper_span'}] {where}{ref.locator if ref else '?'}"
            f" page={citation.page_start} box={ref.box_id if ref else '?'}\n"
            f"    quote: {citation.quote}"
        )
    for conflict in record.conflicts:
        print("conflict:", conflict.metric, "|", " vs ".join(f"{v.value} {v.unit or ''}".strip() for v in conflict.values))
        print("  note:", conflict.note)
    if record.warnings:
        print("warnings:")
        for warning in record.warnings:
            print("  -", warning)


def main() -> None:
    store, notes = build()
    records = QAStore()
    service = GroundedAnswerService(
        store=store,
        client=DevExtractiveClient(),
        notes=notes,
        cards=ExperimentStore(papers=store),
    )

    show("1. 有依据（两篇论文数值不一致，分别引用）", service.ask(
        box_id=BOX, question=QUESTION, records=records
    ))
    show("2. 证据不足（盒内没有 XPS 资料）", service.ask(
        box_id=BOX, question="What did XPS show for the N 1s peak area ratio of the biochar?", records=records
    ))

    isolated = service.ask(box_id=BOX, question=QUESTION, records=records)
    quotes = [citation.quote for citation in isolated.record.citations]
    boxes = sorted({citation.source_ref.box_id for citation in isolated.record.citations})
    print("\n=== 3. 盒子隔离：同一问题，另一个盒子的 999.9 mg/g 不进入本盒回答 ===")
    print("status:", isolated.status.value, "| cited boxes:", boxes)
    print("cited values:", sorted(re.findall(r"\d+(?:\.\d+)? mg/g", " ".join(quotes))))

    show("3b. 同一问题换到另一个盒子：只读到另一个盒子的资料", service.ask(
        box_id=OTHER, question=QUESTION, records=records
    ))
    show("4. 缺盒子上下文（拒绝生成，不写记录）", service.ask(
        box_id="", question=QUESTION, records=records
    ))
    print("\nrecords saved:", len(records.for_box(BOX)), "in", BOX,
          "|", len(records.for_box(OTHER)), "in", OTHER)


if __name__ == "__main__":
    main()
