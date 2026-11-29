"""The translation client seam: how a model/Agent interface is plugged in, and
what the service demands back from it.

Nothing here talks to a network. Whoever owns model access (the Agent layer)
implements `translate(request) -> TranslationResponse`; the service stays free
of provider details, and every response is validated against the request before
a single character is written to an evidence span.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..parsing.models import ErrorInfo
from ..parsing.segment import detect_language
from .errors import (
    CLIENT_FAILED,
    CLIENT_UNAVAILABLE,
    EMPTY_RESULT,
    MAPPING_MISMATCH,
    OUTPUT_NOT_TRANSLATED,
    OUTPUT_SUSPECT_LENGTH,
    TranslationError,
    as_error_info,
)
from .models import DEFAULT_SETTINGS, TranslationSettings


@dataclass
class SourceUnit:
    """One piece of text sent to the model: a span, or a sub-piece of a span.

    `unit_id` is echoed back when the client can carry ids through; `evidence_id`
    and `paragraph_index` stay on it so logs and errors always name the paragraph.
    """

    unit_id: str
    evidence_id: str
    paragraph_index: int | None
    text: str
    source_language: str | None = None


@dataclass
class TranslationRequest:
    batch_id: str
    target_language: str
    units: list[SourceUnit]
    request_id: str | None = None
    source_language: str | None = None

    @property
    def total_chars(self) -> int:
        return sum(len(unit.text) for unit in self.units)


@dataclass
class TranslatedUnit:
    text: str | None
    unit_id: str | None = None
    index: int | None = None


@dataclass
class TranslationResponse:
    units: list[TranslatedUnit] = field(default_factory=list)
    notes: str | None = None


class TranslationClient(Protocol):
    """Contract for a translation backend.

    Raise `TranslationError` for an upstream failure (that code is reported as
    given); any other exception is sanitised to `TRANSLATE_CLIENT_UNAVAILABLE`
    so provider messages never reach the UI.
    """

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        ...


@dataclass
class BatchOutcome:
    """Validated result for one batch: usable texts and per-unit refusals."""

    translated: dict[str, str]
    errors: dict[str, ErrorInfo]
    batch_error: ErrorInfo | None = None


def call_translate(
    client: object,
    request: TranslationRequest,
    *,
    settings: TranslationSettings = DEFAULT_SETTINGS,
) -> BatchOutcome:
    """Run one batch through `client` and validate what came back.

    Never raises: an unreachable or misbehaving backend becomes a batch-level
    `ErrorInfo` so the other batches still get their chance.
    """

    try:
        response = client.translate(request)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - provider failures are data, not crashes
        error = as_error_info(exc)
        return _reject_batch(request, error)
    try:
        return match_units(request, response, settings=settings)
    except TranslationError as exc:
        return _reject_batch(request, exc.error_info)


def match_units(
    request: TranslationRequest,
    response: TranslationResponse | list[TranslatedUnit] | None,
    *,
    settings: TranslationSettings = DEFAULT_SETTINGS,
) -> BatchOutcome:
    """Map a response back onto the requested units, or refuse the batch.

    Two mapping modes are accepted, because real clients do both:
    id mode (every returned unit echoes `unit_id`) and positional mode (no ids,
    and only valid when the count matches exactly). Anything else - a short or
    long list, an unknown or duplicated id, mixed modes - fails the *whole*
    batch rather than letting a translation land on the wrong paragraph.
    """

    units = _normalise_response(response)
    requested = {unit.unit_id: unit for unit in request.units}
    if not requested:
        return BatchOutcome(translated={}, errors={})
    if not units:
        error = TranslationError(
            EMPTY_RESULT, details=_batch_details(request, received=0)
        ).error_info
        return _reject_batch(request, error)

    with_ids = [unit for unit in units if isinstance(unit.unit_id, str) and unit.unit_id]
    if 0 < len(with_ids) < len(units):
        error = TranslationError(
            MAPPING_MISMATCH,
            details={**_batch_details(request, received=len(units)), "reason": "mixed_mapping"},
        ).error_info
        return _reject_batch(request, error)

    if len(with_ids) == len(units):
        return _map_by_id(request, units, requested, settings)
    return _map_by_position(request, units, requested, settings)


def _map_by_id(
    request: TranslationRequest,
    units: list[TranslatedUnit],
    requested: dict[str, SourceUnit],
    settings: TranslationSettings,
) -> BatchOutcome:
    if len(units) != len(requested) or len({unit.unit_id for unit in units}) != len(units):
        seen = {unit.unit_id for unit in units}
        error = TranslationError(
            MAPPING_MISMATCH,
            details={
                **_batch_details(request, received=len(units)),
                "unknown_units": len(seen - set(requested)),
                "duplicate_or_extra": len(units) - len(seen),
            },
        ).error_info
        return _reject_batch(request, error)

    texts: dict[str, str] = {}
    errors: dict[str, ErrorInfo] = {}
    for unit in units:
        source = requested.get(unit.unit_id or "")
        if source is None:
            error = TranslationError(
                MAPPING_MISMATCH,
                details={
                    **_batch_details(request, received=len(units)),
                    "reason": "unexpected_unit_id",
                },
            ).error_info
            return _reject_batch(request, error)
        _check_text(source, unit, request.target_language, settings, texts, errors)
    return BatchOutcome(translated=texts, errors=errors)


def _map_by_position(
    request: TranslationRequest,
    units: list[TranslatedUnit],
    requested: dict[str, SourceUnit],
    settings: TranslationSettings,
) -> BatchOutcome:
    if len(units) != len(requested):
        error = TranslationError(
            MAPPING_MISMATCH,
            details={
                **_batch_details(request, received=len(units)),
                "reason": "count_mismatch",
                "hint": "客户端未回传 unit_id，返回条数必须与请求条数一致",
            },
        ).error_info
        return _reject_batch(request, error)

    texts: dict[str, str] = {}
    errors: dict[str, ErrorInfo] = {}
    for unit, source in zip(units, request.units):
        _check_text(source, unit, request.target_language, settings, texts, errors)
    return BatchOutcome(translated=texts, errors=errors)


def _check_text(
    source: SourceUnit,
    unit: TranslatedUnit,
    target_language: str,
    settings: TranslationSettings,
    texts: dict[str, str],
    errors: dict[str, ErrorInfo],
) -> None:
    """Per-unit content checks: empty, wrong type, truncation, wrong language."""

    text = unit.text
    if text is None or (isinstance(text, str) and not text.strip()):
        errors[source.unit_id] = TranslationError(
            EMPTY_RESULT,
            details={"evidence_id": source.evidence_id, "paragraph_index": source.paragraph_index},
        ).error_info
        return
    if not isinstance(text, str):
        errors[source.unit_id] = TranslationError(
            CLIENT_FAILED,
            message="翻译服务返回的内容格式不正确，本段未写入译文，可以重试。",
            details={"evidence_id": source.evidence_id, "reason": "not_a_string"},
        ).error_info
        return

    cleaned = text.strip()
    source_chars = len(source.text.strip())
    if source_chars >= settings.ratio_guard_min_chars:
        ratio = len(cleaned) / source_chars
        if ratio < settings.min_output_ratio or ratio > settings.max_output_ratio:
            errors[source.unit_id] = TranslationError(
                OUTPUT_SUSPECT_LENGTH,
                details={
                    "evidence_id": source.evidence_id,
                    "paragraph_index": source.paragraph_index,
                    "source_chars": source_chars,
                    "translated_chars": len(cleaned),
                    "ratio": round(ratio, 3),
                },
            ).error_info
            return

    detected = detect_language(cleaned) if settings.language_guard else None
    if detected and detected != target_language:
        errors[source.unit_id] = TranslationError(
            OUTPUT_NOT_TRANSLATED,
            details={
                "evidence_id": source.evidence_id,
                "paragraph_index": source.paragraph_index,
                "detected_language": detected,
                "target_language": target_language,
            },
        ).error_info
        return

    texts[source.unit_id] = cleaned


def _reject_batch(request: TranslationRequest, error: ErrorInfo) -> BatchOutcome:
    return BatchOutcome(
        translated={},
        errors={unit.unit_id: error for unit in request.units},
        batch_error=error,
    )


def _batch_details(request: TranslationRequest, *, received: int) -> dict[str, object]:
    return {
        "batch_id": request.batch_id,
        "requested_units": len(request.units),
        "received_units": received,
        "target_language": request.target_language,
    }


def _normalise_response(
    response: TranslationResponse | list[TranslatedUnit] | None,
) -> list[TranslatedUnit]:
    if response is None:
        return []
    if isinstance(response, TranslationResponse):
        return list(response.units)
    if isinstance(response, list):
        return [item for item in response if isinstance(item, TranslatedUnit)]
    raise TranslationError(
        CLIENT_FAILED,
        message="翻译服务返回内容无法解析，本段未写入译文，可以重试。",
        details={"reason": "unexpected_response_type"},
    )
