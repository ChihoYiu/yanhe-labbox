"""Task 3.5 — paragraph translation for LabBox papers.

Public surface for the reading flow:

    from labbox.parsing import parse_pdf_file, PaperStore
    from labbox.translation import TranslationService, DevPlaceholderClient

    service = TranslationService(store, DevPlaceholderClient())
    task = service.start(paper_id, box_id=box_id, target_language="zh")
    task = service.retry(task.id)          # only the failed paragraphs

`target_language` is always an explicit request parameter or a user setting.
Every result is a `TranslationTask`: one segment per evidence span, with
`evidence_id`, `paragraph_index`, `target_language`, `translated_text` and a
`processing_status` of completed / partial / failed, plus per-segment
`error.code` / `message` / `retryable` — see docs/数据结构与接口字段约定.md.

The model itself is injected as a `TranslationClient`; no provider is wired up
in this repository yet, so real model calls are unverified. `DevPlaceholderClient`
is a labelled stand-in for UI wiring only.
"""

from __future__ import annotations

from .chunk import build_units, merge_sub_translations, pack_batches, split_unit_text
from .client import (
    SourceUnit,
    TranslatedUnit,
    TranslationClient,
    TranslationRequest,
    TranslationResponse,
    call_translate,
    match_units,
)
from .dev_client import DevPlaceholderClient
from .errors import (
    CLIENT_FAILED,
    CLIENT_UNAVAILABLE,
    EMPTY_RESULT,
    LANGUAGE_CONFLICT,
    MAPPING_MISMATCH,
    NO_CONTENT,
    NO_USABLE_OUTPUT,
    OUTPUT_NOT_TRANSLATED,
    OUTPUT_SUSPECT_LENGTH,
    PAPER_NOT_FOUND,
    TARGET_EQUALS_SOURCE,
    TARGET_LANGUAGE_REQUIRED,
    UNSUPPORTED_TARGET_LANGUAGE,
    TranslationError,
)
from .models import (
    DEFAULT_SETTINGS,
    TranslationSegment,
    TranslationSettings,
    TranslationTask,
    task_from_dict,
    translation_response,
)
from .service import PLACEHOLDER_WARNING, TranslationService, translate_paper

__all__ = [
    "DEFAULT_SETTINGS",
    "SourceUnit",
    "TranslationClient",
    "TranslationError",
    "TranslationRequest",
    "TranslationResponse",
    "TranslationSegment",
    "TranslationService",
    "TranslationSettings",
    "TranslationTask",
    "TranslatedUnit",
    "DevPlaceholderClient",
    "PLACEHOLDER_WARNING",
    "build_units",
    "call_translate",
    "match_units",
    "merge_sub_translations",
    "pack_batches",
    "split_unit_text",
    "task_from_dict",
    "translate_paper",
    "translation_response",
    "CLIENT_FAILED",
    "CLIENT_UNAVAILABLE",
    "EMPTY_RESULT",
    "LANGUAGE_CONFLICT",
    "MAPPING_MISMATCH",
    "NO_CONTENT",
    "NO_USABLE_OUTPUT",
    "OUTPUT_NOT_TRANSLATED",
    "OUTPUT_SUSPECT_LENGTH",
    "PAPER_NOT_FOUND",
    "TARGET_EQUALS_SOURCE",
    "TARGET_LANGUAGE_REQUIRED",
    "UNSUPPORTED_TARGET_LANGUAGE",
]
