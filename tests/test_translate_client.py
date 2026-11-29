"""Response validation: how a batch is mapped back onto the requested paragraphs.

The rule under test is that an untrustworthy mapping never writes anything: the
service would rather fail a whole batch than put one paragraph's translation on
another paragraph's `evidence_id`.
"""

from __future__ import annotations

import pytest

from labbox.translation import errors as codes
from labbox.translation.client import (
    SourceUnit,
    TranslatedUnit,
    TranslationRequest,
    TranslationResponse,
    call_translate,
    match_units,
)
from labbox.translation.errors import TranslationError
from labbox.translation.models import TranslationSettings

SOURCE = "The adsorption capacity reached 46.2 mg/g at pH 3 within 120 min under 100 rpm shaking."


def make_request(count: int = 2, *, target: str = "zh") -> TranslationRequest:
    return TranslationRequest(
        batch_id="task-0",
        target_language=target,
        source_language="en",
        units=[
            SourceUnit(
                unit_id=f"ev-{index}#0",
                evidence_id=f"ev-{index}",
                paragraph_index=index,
                text=SOURCE,
                source_language="en",
            )
            for index in range(count)
        ],
    )


def translated(request: TranslationRequest) -> list[TranslatedUnit]:
    """A believable Chinese answer: CJK-heavy, so both content guards pass."""

    filler = "吸附容量在三百分钟内达到平衡"
    return [
        TranslatedUnit(
            unit_id=unit.unit_id,
            index=index,
            text=filler * max(1, len(unit.text) // len(filler)),
        )
        for index, unit in enumerate(request.units)
    ]


def test_id_mode_maps_each_answer_onto_its_own_paragraph():
    request = make_request(3)
    outcome = match_units(request, TranslationResponse(units=list(reversed(translated(request)))))

    assert set(outcome.translated) == {"ev-0#0", "ev-1#0", "ev-2#0"}
    assert outcome.errors == {}
    assert outcome.batch_error is None


def test_shuffled_answers_do_not_shuffle_the_mapping():
    request = make_request(3)
    units = translated(request)
    units[0], units[1] = units[1], units[0]

    outcome = match_units(request, TranslationResponse(units=units))

    assert set(outcome.errors) == set()
    assert set(outcome.translated) == {"ev-0#0", "ev-1#0", "ev-2#0"}


def test_positional_mode_is_accepted_when_the_count_matches():
    request = make_request(2)
    units = [TranslatedUnit(unit_id=None, text=unit.text) for unit in translated(request)]

    outcome = match_units(request, TranslationResponse(units=units))

    assert set(outcome.translated) == {"ev-0#0", "ev-1#0"}


def test_positional_mode_with_wrong_count_refuses_the_batch():
    request = make_request(3)
    units = [TranslatedUnit(unit_id=None, text=unit.text) for unit in translated(request)[:2]]

    outcome = match_units(request, TranslationResponse(units=units))

    assert outcome.translated == {}
    assert outcome.batch_error.code == codes.MAPPING_MISMATCH
    assert outcome.batch_error.retryable is True
    assert set(outcome.errors) == {"ev-0#0", "ev-1#0", "ev-2#0"}


def test_short_answer_refuses_the_batch_instead_of_guessing():
    request = make_request(3)

    outcome = match_units(request, TranslationResponse(units=translated(request)[:2]))

    assert outcome.translated == {}
    assert outcome.batch_error.code == codes.MAPPING_MISMATCH


def test_extra_unknown_unit_id_refuses_the_batch():
    request = make_request(2)
    units = translated(request) + [TranslatedUnit(unit_id="ev-9#0", text="吸附容量达到平衡")]

    outcome = match_units(request, TranslationResponse(units=units))

    assert outcome.translated == {}
    assert outcome.batch_error.code == codes.MAPPING_MISMATCH
    assert outcome.batch_error.details["unknown_units"] == 1


def test_duplicated_unit_id_refuses_the_batch():
    request = make_request(2)
    units = translated(request)
    units.append(units[0])

    outcome = match_units(request, TranslationResponse(units=units))

    assert outcome.batch_error.code == codes.MAPPING_MISMATCH
    assert outcome.translated == {}


def test_mixed_id_and_positional_answers_refuse_the_batch():
    request = make_request(2)
    units = translated(request)
    units[0] = TranslatedUnit(unit_id=None, text=units[0].text)

    outcome = match_units(request, TranslationResponse(units=units))

    assert outcome.batch_error.details["reason"] == "mixed_mapping"
    assert outcome.translated == {}


def test_empty_response_is_not_treated_as_success():
    request = make_request(2)

    outcome = match_units(request, TranslationResponse(units=[]))

    assert outcome.batch_error.code == codes.EMPTY_RESULT
    assert outcome.translated == {}


def test_none_response_is_not_treated_as_success():
    outcome = match_units(make_request(1), None)

    assert outcome.batch_error.code == codes.EMPTY_RESULT


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
def test_blank_answer_fails_only_that_unit(blank):
    request = make_request(2)
    units = translated(request)
    units[1] = TranslatedUnit(unit_id="ev-1#0", text=blank)

    outcome = match_units(request, TranslationResponse(units=units))

    assert set(outcome.translated) == {"ev-0#0"}
    assert outcome.errors["ev-1#0"].code == codes.EMPTY_RESULT
    assert outcome.batch_error is None


def test_non_string_answer_is_reported_as_a_client_fault():
    request = make_request(2)
    units = translated(request)
    units[0].text = {"markdown": "not a string"}  # type: ignore[assignment]

    outcome = match_units(request, TranslationResponse(units=units))

    assert outcome.errors["ev-0#0"].code == codes.CLIENT_FAILED
    assert set(outcome.translated) == {"ev-1#0"}


def test_suspiciously_short_answer_is_refused_as_truncation():
    request = make_request(1)

    outcome = match_units(
        request, TranslationResponse(units=[TranslatedUnit(unit_id="ev-0#0", text="吸附")])
    )

    assert outcome.errors["ev-0#0"].code == codes.OUTPUT_SUSPECT_LENGTH
    assert outcome.errors["ev-0#0"].details["ratio"] < 0.12


def test_answer_in_the_wrong_language_is_refused():
    request = make_request(1)
    untranslated = TranslatedUnit(unit_id="ev-0#0", text=SOURCE)

    outcome = match_units(request, TranslationResponse(units=[untranslated]))

    error = outcome.errors["ev-0#0"]
    assert error.code == codes.OUTPUT_NOT_TRANSLATED
    assert error.details["detected_language"] == "en"
    assert error.details["target_language"] == "zh"


def test_language_guard_can_be_disabled_for_stand_in_clients():
    request = make_request(1)
    settings = TranslationSettings(language_guard=False)

    outcome = match_units(
        request, TranslationResponse(units=[TranslatedUnit(unit_id="ev-0#0", text=SOURCE)]),
        settings=settings,
    )

    assert outcome.translated["ev-0#0"] == SOURCE


def test_short_symbols_are_not_length_checked():
    request = TranslationRequest(
        batch_id="task-0",
        target_language="zh",
        units=[
            SourceUnit(
                unit_id="ev-0#0", evidence_id="ev-0", paragraph_index=0, text="R2 = 0.999"
            )
        ],
    )

    outcome = match_units(
        request, TranslationResponse(units=[TranslatedUnit(unit_id="ev-0#0", text="拟合优度")])
    )

    assert outcome.translated == {"ev-0#0": "拟合优度"}


class _LeakyClient:
    def translate(self, request):
        raise RuntimeError("HTTP 503 upstream sk-abcdef123456 at /var/secrets/key.json")


class _TypedClient:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def translate(self, request):
        raise self.error


def test_call_translate_sanitises_an_unexpected_provider_failure():
    request = make_request(2)

    outcome = call_translate(_LeakyClient(), request)

    error = outcome.batch_error
    assert error.code == codes.CLIENT_UNAVAILABLE
    assert error.retryable is True
    assert error.details == {"reason": "RuntimeError"}
    assert "sk-abcdef" not in error.message
    assert "/var/secrets" not in error.message + str(error.details)
    assert set(outcome.errors) == {"ev-0#0", "ev-1#0"}


def test_call_translate_keeps_a_translation_error_code():
    client = _TypedClient(
        TranslationError(codes.CLIENT_FAILED, details={"http_status": 429})
    )

    outcome = call_translate(client, make_request(1))

    assert outcome.batch_error.code == codes.CLIENT_FAILED
    assert outcome.batch_error.details == {"http_status": 429}


def test_call_translate_rejects_a_response_of_the_wrong_shape():
    class _Odd:
        def translate(self, request):
            return "R2 = 0.999"

    outcome = call_translate(_Odd(), make_request(1))

    assert outcome.batch_error.code == codes.CLIENT_FAILED
    assert outcome.translated == {}


def test_call_translate_accepts_a_bare_list_of_units():
    request = make_request(1)

    class _ListClient:
        def translate(self, req):
            return translated(req)

    outcome = call_translate(_ListClient(), request)

    assert set(outcome.translated) == {"ev-0#0"}
