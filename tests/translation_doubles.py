"""Shared translation test doubles.

`MarkerClient` echoes the unit text under a 【MK:lang】 tag. It declares
`is_placeholder`, which turns off the language guard inside the service, so
mapping, ordering and status tests are not fighting a check that exists for real
model output. Tests of the guard itself build responses explicitly.

Nothing here is a translation: the doubles never claim to be one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from labbox.translation.client import (
    TranslatedUnit,
    TranslationRequest,
    TranslationResponse,
)

Mutator = Callable[[list[TranslatedUnit]], list[TranslatedUnit]]


class MarkerClient:
    """Echoes each unit under a 【MK:lang】 tag.

    `blank_paragraphs` withholds one paragraph's answer the *first* time it is
    asked, which is what a retry test needs: the second attempt must be able to
    succeed. A failure that never clears is what `RaisingClient` is for.
    """

    is_placeholder = True
    client_name = "marker"

    def __init__(
        self,
        *,
        mutate: Mutator | None = None,
        blank_paragraphs: Iterable[int] = (),
    ) -> None:
        self.mutate = mutate
        self.blank_paragraphs = set(blank_paragraphs)
        self.blanks_fired: set[int] = set()
        self.requests: list[TranslationRequest] = []

    @property
    def batch_count(self) -> int:
        return len(self.requests)

    @property
    def requested_unit_ids(self) -> list[str]:
        return [unit.unit_id for request in self.requests for unit in request.units]

    @property
    def requested_paragraphs(self) -> list[int | None]:
        return [unit.paragraph_index for request in self.requests for unit in request.units]

    def last_request(self) -> TranslationRequest:
        return self.requests[-1]

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        self.requests.append(request)
        units: list[TranslatedUnit] = []
        for index, unit in enumerate(request.units):
            if (
                unit.paragraph_index in self.blank_paragraphs
                and unit.paragraph_index not in self.blanks_fired
            ):
                self.blanks_fired.add(unit.paragraph_index)
                units.append(TranslatedUnit(unit_id=unit.unit_id, index=index, text=None))
                continue
            marker = f"【MK:{request.target_language}】"
            units.append(
                TranslatedUnit(unit_id=unit.unit_id, index=index, text=f"{marker}{unit.text}")
            )
        if self.mutate is not None:
            units = self.mutate(units)
        return TranslationResponse(units=units)


class RaisingClient:
    """Every call fails the same way, once or forever."""

    client_name = "raising"

    def __init__(self, error: Exception, *, fail_first: int = 0) -> None:
        self.error = error
        self.fail_first = fail_first
        self.requests: list[TranslationRequest] = []

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        self.requests.append(request)
        if self.fail_first and len(self.requests) > self.fail_first:
            return TranslationResponse(
                units=[
                    TranslatedUnit(unit_id=unit.unit_id, text=f"【MK】{unit.text}")
                    for unit in request.units
                ]
            )
        raise self.error


class UntranslatedClient:
    """A real-shaped backend that never actually translates: guard tests use it."""

    client_name = "untranslated"

    def __init__(self, *, truncate_first: bool = False) -> None:
        self.truncate_first = truncate_first
        self.requests: list[TranslationRequest] = []

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        self.requests.append(request)
        units = []
        for index, unit in enumerate(request.units):
            text = unit.text
            if self.truncate_first and index == 0:
                text = text[:6]
            units.append(TranslatedUnit(unit_id=unit.unit_id, index=index, text=text))
        return TranslationResponse(units=units)


def drop_last(units: list[TranslatedUnit]) -> list[TranslatedUnit]:
    return units[:-1]


def reversed_units(units: list[TranslatedUnit]) -> list[TranslatedUnit]:
    return list(reversed(units))


def strip_ids(units: list[TranslatedUnit]) -> list[TranslatedUnit]:
    return [TranslatedUnit(unit_id=None, index=None, text=unit.text) for unit in units]


def duplicate_first(units: list[TranslatedUnit]) -> list[TranslatedUnit]:
    return list(units) + [units[0]]


def ghost_unit(units: list[TranslatedUnit]) -> list[TranslatedUnit]:
    return list(units) + [TranslatedUnit(unit_id="not-requested#0", text="ghost")]


def mixed_ids(units: list[TranslatedUnit]) -> list[TranslatedUnit]:
    out = list(units)
    out[0] = TranslatedUnit(unit_id=None, index=None, text=out[0].text)
    return out
