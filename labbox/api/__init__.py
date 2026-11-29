"""HTTP integration layer for LabBox (member A handoff).

Run with ``labbox-api`` or ``python -m labbox.api.app``. The routes are thin
adapters over the feature modules in this repository; the modules stay the source
of truth and every response follows section 10 of
``docs/数据结构与接口字段约定.md``.
"""

from __future__ import annotations

__all__ = ["app", "main"]


def __getattr__(name: str):
    if name in __all__:
        from . import app as module

        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
