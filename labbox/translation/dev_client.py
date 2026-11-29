"""Dev-only translation client for wiring up the UI before a model is available.

There is no translation backend in this repository yet and no credentials in this
environment, so real model calls are unverified. This class exists so member A
can build progress, paragraph rendering and retry states against a shaped result:
it returns the *original* text behind a `【DEV…】` marker, never invented prose,
and the service stamps every task it produces with
`client_kind="dev_placeholder"` plus a warning saying the text is not a real
translation. Production code must inject a real `TranslationClient`.
"""

from __future__ import annotations

from .client import TranslationRequest, TranslationResponse, TranslatedUnit

MARKER = "【DEV未翻译·{language}】"


class DevPlaceholderClient:
    """Deterministic, obviously-fake stand-in for a model service."""

    is_placeholder = True
    client_name = "dev_placeholder"

    def __init__(self, *, marker: str = MARKER) -> None:
        self.marker = marker
        self.calls: list[TranslationRequest] = []

    @property
    def requested_units(self) -> int:
        return sum(len(request.units) for request in self.calls)

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        self.calls.append(request)
        marker = self.marker.format(language=request.target_language)
        return TranslationResponse(
            units=[
                TranslatedUnit(
                    unit_id=unit.unit_id,
                    index=index,
                    text=f"{marker}{unit.text}",
                )
                for index, unit in enumerate(request.units)
            ]
        )
