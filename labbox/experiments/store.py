"""Box-scoped home for experiment cards, layered on the paper store.

The cards live beside a `PaperStore` instead of inside it: `labbox.parsing` is
task 3.2's module and must not import experiment types back. What the layering
buys is one place that enforces the isolation rule for cards —
:meth:`ExperimentStore.add` refuses a record whose `paper_id` points at another
box, so a card can never cite a paper its own box cannot open.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from labbox.extraction.models import ExperimentInfo, experiment_from_dict
from labbox.parsing.models import SCHEMA_VERSION
from labbox.parsing.store import PaperStore


class ExperimentStoreError(ValueError):
    pass


@dataclass
class ExperimentStore:
    papers: PaperStore
    _items: dict[str, ExperimentInfo] = field(default_factory=dict, repr=False)

    def add(self, experiment: ExperimentInfo) -> str:
        if not experiment.box_id:
            raise ExperimentStoreError("实验卡片缺少 box_id：每张卡片必须属于一个课题盒子")
        if experiment.paper_id:
            paper = self.papers.paper_in_box(experiment.paper_id, experiment.box_id)
            if paper is None:
                known = self.papers.paper_of(experiment.paper_id)
                detail = (
                    f"该论文属于盒子 {known.box_id}" if known else "该论文不存在或尚未解析"
                )
                raise ExperimentStoreError(
                    f"卡片 {experiment.id} 的 paper_id={experiment.paper_id} 不在盒子 "
                    f"{experiment.box_id} 中：{detail}"
                )
        self._items[experiment.id] = experiment
        return experiment.id

    def get(self, experiment_id: str, box_id: str) -> ExperimentInfo | None:
        """`None` for a card owned by another box, not for a missing card."""

        item = self._items.get(experiment_id)
        if item is None or item.box_id != box_id:
            return None
        return item

    def require(self, experiment_id: str, box_id: str) -> ExperimentInfo:
        item = self.get(experiment_id, box_id)
        if item is None:
            raise ExperimentStoreError(f"盒子 {box_id} 中没有实验卡片：{experiment_id}")
        return item

    def list(self, box_id: str, *, paper_id: str | None = None) -> list[ExperimentInfo]:
        out = [item for item in self._items.values() if item.box_id == box_id]
        if paper_id is not None:
            out = [item for item in out if item.paper_id == paper_id]
        return out

    def __len__(self) -> int:
        return len(self._items)

    def export(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "experiments": [item.to_dict() for item in self._items.values()],
        }

    @classmethod
    def load(cls, payload: dict[str, Any], papers: PaperStore) -> "ExperimentStore":
        """Reload one document; cards of unknown boxes are kept but stay invisible
        to `list`/`get` calls for other boxes."""

        store = cls(papers=papers)
        for raw in payload.get("experiments", []):
            store.add(experiment_from_dict(raw))
        return store
