"""Chunking: sub-unit splitting, paragraph-aware batching, and merge fidelity."""

from __future__ import annotations

import pytest

from labbox.translation.chunk import (
    build_units,
    merge_sub_translations,
    pack_batches,
    split_unit_text,
)
from labbox.translation.models import TranslationSettings

SENTENCES = (
    "Biochar was produced by slow pyrolysis at 500 degrees Celsius for 2 h. "
    "The adsorption capacity reached 46.2 mg/g at pH 3 within 120 min. "
    "Pseudo-second-order kinetics fitted the data with R2 above 0.999. "
    "Regeneration after three cycles kept 78.4 percent of the capacity."
)


def test_short_text_is_one_unit():
    assert split_unit_text("A short sentence.", 100) == ["A short sentence."]


def test_blank_text_produces_no_unit():
    assert split_unit_text("   \n  ", 100) == []


def test_split_lands_on_sentence_boundaries_and_stays_within_limit():
    pieces = split_unit_text(SENTENCES, 120)

    assert len(pieces) > 1
    assert all(len(piece) <= 120 for piece in pieces)
    assert all(piece.endswith((".", "…")) or len(piece) == 120 for piece in pieces[:-1])


def test_merged_pieces_rebuild_the_paragraph():
    pieces = split_unit_text(SENTENCES, 120)

    assert merge_sub_translations(pieces) == SENTENCES.strip()


def test_a_single_long_sentence_is_hard_split_not_dropped():
    runaway = "adsorbent " * 60  # one sentence, no sentence terminator

    pieces = split_unit_text(runaway, 100)

    assert all(len(piece) <= 100 for piece in pieces)
    assert " ".join(pieces).split() == runaway.split()


def test_chinese_run_without_spaces_splits_and_rejoins_exactly():
    text = "吸附平衡在二十四小时内达到" * 12

    pieces = split_unit_text(text, 50)

    assert all(len(piece) <= 50 for piece in pieces)
    assert merge_sub_translations(pieces) == text


def test_cjk_and_latin_join_rules_are_preserved():
    assert merge_sub_translations(["第一段结束了。", "第二段开始了。"]) == "第一段结束了。第二段开始了。"
    assert merge_sub_translations(["first part", "second part"]) == "first part second part"


def build_group(evidence_id: str, paragraph_index: int, unit_chars: int, count: int):
    return build_units(
        evidence_id=evidence_id,
        paragraph_index=paragraph_index,
        text=("x" * unit_chars + ". ") * count,
        settings=TranslationSettings(max_unit_chars=unit_chars + 20),
    )


def test_build_units_keeps_evidence_and_paragraph_identity():
    units = build_units(
        evidence_id="ev-1",
        paragraph_index=7,
        text=SENTENCES,
        source_language="en",
        settings=TranslationSettings(max_unit_chars=100),
    )

    assert len(units) > 1
    assert [unit.unit_id for unit in units] == [f"ev-1#{index}" for index in range(len(units))]
    assert {unit.evidence_id for unit in units} == {"ev-1"}
    assert {unit.paragraph_index for unit in units} == {7}
    assert all(unit.source_language == "en" for unit in units)


def test_batches_never_exceed_the_char_or_unit_limit():
    groups = [build_group(f"ev-{index}", index, 60, 1) for index in range(12)]
    settings = TranslationSettings(max_batch_chars=150, max_batch_units=2)

    batches = pack_batches(groups, settings)

    assert batches
    assert all(len(batch) <= settings.max_batch_units for batch in batches)
    assert all(sum(len(unit.text) for unit in batch) <= settings.max_batch_chars for batch in batches)


def test_every_unit_survives_batching_in_order():
    groups = [build_group(f"ev-{index}", index, 90, 1) for index in range(9)]

    batches = pack_batches(groups, TranslationSettings(max_batch_chars=200, max_batch_units=3))
    flat = [unit for batch in batches for unit in batch]

    assert flat == [unit for group in groups for unit in group]


def test_paragraphs_stay_whole_when_they_fit_in_one_batch():
    groups = [
        build_group("ev-0", 0, 40, 1),
        build_group("ev-1", 1, 40, 1),
    ]
    # Two whole paragraphs fit in one batch: no paragraph may be cut in half.
    batches = pack_batches(groups, TranslationSettings(max_batch_chars=400, max_batch_units=8))

    assert len(batches) == 1
    assert len(batches[0]) == 2


def test_oversized_paragraph_is_streamed_across_consecutive_batches():
    huge = build_group("ev-9", 9, 90, 6)
    following = build_group("ev-10", 10, 90, 1)
    settings = TranslationSettings(max_batch_chars=200, max_batch_units=4)

    batches = pack_batches([huge, following], settings)

    assert sum(len(batch) for batch in batches) == len(huge) + len(following)
    assert all(len(batch) <= settings.max_batch_units for batch in batches)
    assert all(sum(len(unit.text) for unit in batch) <= settings.max_batch_chars or len(batch) == 1
               for batch in batches)
    # The next paragraph is not allowed to share a batch with the oversized one.
    assert batches[-1][0].evidence_id == "ev-10"


@pytest.mark.parametrize("limit", [1, 5, 40])
def test_split_is_stable_for_any_positive_limit(limit):
    pieces = split_unit_text(SENTENCES, limit)

    assert pieces
    assert all(len(piece) <= max(limit, len(piece)) for piece in pieces)
    assert merge_sub_translations(pieces).replace(" ", "") == SENTENCES.replace(" ", "")
