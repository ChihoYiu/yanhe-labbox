"""Knobs for one retrieval run (task 4.2).

Only two numbers decide what the caller may treat as evidence: `min_relevance`
and `limit`. Everything else exists to keep a single source type from crowding
the others out of the candidate pool.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

SOURCE_PAPER = "paper_span"
SOURCE_EXPERIMENT = "experiment_card"
SOURCE_NOTE = "note"
SOURCE_TYPES = (SOURCE_PAPER, SOURCE_EXPERIMENT, SOURCE_NOTE)

DEFAULT_MIN_RELEVANCE = 0.30
DEFAULT_LIMIT = 10
DEFAULT_PER_SOURCE_LIMIT = 20

_CONFIG_FIELDS = ("min_relevance", "limit", "per_source_limit", "sources")
_NUMBER = {"min_relevance": float, "limit": int, "per_source_limit": int}


class RetrievalConfigError(ValueError):
    """The requested knobs cannot be honoured."""


@dataclass(frozen=True)
class RetrievalConfig:
    """How hard to filter, and how many results to hand back.

    `min_relevance` is a floor on the *ranking score* described in
    :mod:`labbox.retrieval.scoring`. It is not a probability and not a statement
    about whether a paper claim is true: it only says "this fragment is close
    enough to the question to be quoted as evidence".
    """

    min_relevance: float = DEFAULT_MIN_RELEVANCE
    limit: int = DEFAULT_LIMIT
    per_source_limit: int = DEFAULT_PER_SOURCE_LIMIT
    sources: tuple[str, ...] = SOURCE_TYPES

    def __post_init__(self) -> None:
        if not 0.0 <= float(self.min_relevance) <= 1.0:
            raise RetrievalConfigError("min_relevance 必须在 0 到 1 之间")
        if int(self.limit) < 1:
            raise RetrievalConfigError("limit 必须大于等于 1")
        if int(self.per_source_limit) < 1:
            raise RetrievalConfigError("per_source_limit 必须大于等于 1")
        unknown = [name for name in self.sources if name not in SOURCE_TYPES]
        if unknown:
            raise RetrievalConfigError(f"未知的检索来源类型：{'、'.join(unknown)}")
        if not self.sources:
            raise RetrievalConfigError("至少需要保留一种检索来源")

    @property
    def searches_papers(self) -> bool:
        return SOURCE_PAPER in self.sources

    @property
    def searches_experiments(self) -> bool:
        return SOURCE_EXPERIMENT in self.sources

    @property
    def searches_notes(self) -> bool:
        return SOURCE_NOTE in self.sources

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_relevance": round(float(self.min_relevance), 3),
            "limit": self.limit,
            "per_source_limit": self.per_source_limit,
            "sources": list(self.sources),
        }

    @classmethod
    def from_request(cls, payload: Mapping[str, Any] | None) -> "RetrievalConfig":
        """Build knobs from an API body, ignoring keys this version does not know.

        Unknown keys are dropped rather than rejected so member A can ship a
        field ahead of the backend; unknown *values* still fail, because silently
        running with a wrong source type would look like "no results found".
        """

        data = {key: value for key, value in (payload or {}).items() if key in _CONFIG_FIELDS}
        if data.get("sources") is not None:
            raw = data["sources"]
            if isinstance(raw, str) or not isinstance(raw, Iterable):
                raise RetrievalConfigError("sources 必须是来源类型列表")
            data["sources"] = tuple(str(name) for name in raw)
        # An explicit null means "not provided" and has to fall back to the default,
        # not reach `__post_init__` where it would look like a wrong value.
        data = {key: value for key, value in data.items() if value is not None}
        try:
            for key in ("min_relevance", "per_source_limit", "limit"):
                if key in data:
                    data[key] = _NUMBER[key](data[key])
            return cls(**data)
        except RetrievalConfigError:
            raise
        except (TypeError, ValueError) as exc:  # a knob arrived as e.g. "abc"
            raise RetrievalConfigError(f"检索参数格式不正确：{exc}") from exc

    @classmethod
    def default(cls) -> "RetrievalConfig":
        return cls()


NO_EVIDENCE_MESSAGE = "当前盒子中没有找到足够相关依据"

SCORE_SEMANTICS = (
    "relevance 是同一盒子内的排序分（0-1），只用于比较候选之间的相对相关性；"
    "它不是概率，也不是对论文结论可信度的判断。"
)


__all__ = [
    "DEFAULT_LIMIT",
    "DEFAULT_MIN_RELEVANCE",
    "DEFAULT_PER_SOURCE_LIMIT",
    "NO_EVIDENCE_MESSAGE",
    "SOURCE_EXPERIMENT",
    "SOURCE_NOTE",
    "SOURCE_PAPER",
    "SOURCE_TYPES",
    "RetrievalConfig",
    "RetrievalConfigError",
]
