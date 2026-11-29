"""Translation service behaviour: ordering, mapping, statuses, retry, write-back.

Every case here runs the real parser, so `evidence_id` / `paragraph_index` come
from task 3.2 rather than from a fixture that could hide a mapping bug.
"""

from __future__ import annotations

import copy

import pytest

from labbox.parsing import PaperStore, parse_pasted_text
from labbox.parsing.models import ProcessingStatus
from labbox.translation import errors as codes
from labbox.translation.errors import TranslationError
from labbox.translation.models import (
    TranslationSettings,
    task_from_dict,
    translation_response,
)
from labbox.translation.service import PLACEHOLDER_WARNING, TranslationService, translate_paper

from translation_doubles import (
    MarkerClient,
    RaisingClient,
    UntranslatedClient,
    duplicate_first,
    reversed_units,
)

BOX = "box-aaaaaaaa-0000-0000-0000-000000000001"
OTHER_BOX = "box-aaaaaaaa-0000-0000-0000-000000000002"

PARAGRAPHS = [
    "Biochar was produced by slow pyrolysis at 500 degrees Celsius for 2 h under nitrogen.",
    "The adsorption capacity reached 46.2 mg/g at pH 3 within 120 min under 100 rpm shaking.",
    "Pseudo-second-order kinetics described the data with R2 above 0.999 for every tested dose.",
    "Regeneration after three cycles kept 78.4 percent of the original adsorption capacity.",
]

CHINESE_PARAGRAPH = (
    "生物炭对亚甲基蓝的吸附在二十四小时内达到平衡，实验表明投加量越大去除率越高但单位吸附量下降。"
    "拟二级动力学模型的拟合优度高于零点九九九，颗粒内扩散模型并不能解释全部实验数据。"
)


def build_store(paragraphs=None, *, box_id: str = BOX):
    text = "\n\n".join(paragraphs or PARAGRAPHS)
    result = parse_pasted_text(text, box_id=box_id)
    assert not result.failed, result.error.to_dict()
    store = PaperStore()
    store.add(result)
    paper_id = result.paper.id
    return store, paper_id, store.spans(box_id, paper_id=paper_id)


def service_for(store: PaperStore, client, **settings_kwargs) -> TranslationService:
    settings = TranslationSettings(**settings_kwargs) if settings_kwargs else TranslationSettings()
    return TranslationService(store, client, settings=settings)


def test_every_paragraph_is_translated_and_position_is_untouched():
    store, paper_id, spans = build_store()
    before = [(span.id, span.text, span.paragraph_index, span.page_start, span.language) for span in spans]

    task = translate_paper(store, MarkerClient(), paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == ProcessingStatus.COMPLETED.value
    assert task.progress["completed"] == len(spans)
    assert [(span.id, span.text, span.paragraph_index, span.page_start, span.language) for span in spans] == before
    for span in spans:
        assert span.translated_language == "zh"
        assert span.translation_status == "completed"
        assert span.translated_text and span.translated_text.startswith("【MK:zh】")
        assert span.translated_text.endswith(span.text)


def test_segments_are_reported_in_paragraph_order_with_their_evidence_ids():
    store, paper_id, spans = build_store()

    task = translate_paper(store, MarkerClient(), paper_id, box_id=BOX, target_language="zh")

    assert [segment.paragraph_index for segment in task.segments] == [
        span.paragraph_index for span in spans
    ]
    assert [segment.evidence_id for segment in task.segments] == [span.id for span in spans]
    assert [segment.source_language for segment in task.segments] == ["en"] * len(spans)
    assert all(segment.target_language == "zh" for segment in task.segments)


def test_a_shuffled_answer_is_still_written_to_its_own_paragraph():
    store, paper_id, spans = build_store()
    client = MarkerClient(mutate=reversed_units)

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == "completed"
    for span in spans:
        segment = task.segment(span.id)
        assert segment.translated_text.endswith(span.text), "a translation landed on another paragraph"


def test_batches_respect_the_limit_and_cover_every_paragraph_exactly_once():
    store, paper_id, spans = build_store()
    client = MarkerClient()
    service = service_for(store, client, max_batch_chars=180, max_batch_units=2)

    task = service.start(paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == "completed"
    assert client.batch_count > 1, "the paper was sent in one request"
    assert all(
        sum(len(unit.text) for unit in request.units) <= 180 or len(request.units) == 1
        for request in client.requests
    )
    assert sorted(client.requested_paragraphs) == sorted(span.paragraph_index for span in spans)
    assert len(set(client.requested_unit_ids)) == len(client.requested_unit_ids)


def test_a_long_paragraph_is_split_then_merged_into_one_translation():
    long_paragraph = " ".join(PARAGRAPHS) * 2  # ~750 characters, one paragraph
    store, paper_id, spans = build_store([long_paragraph])
    client = MarkerClient()
    service = service_for(store, client, max_unit_chars=120)

    task = service.start(paper_id, box_id=BOX, target_language="zh")

    span = spans[0]
    segment = task.segments[0]
    assert segment.unit_count > 1
    assert client.requested_unit_ids == [f"{span.id}#{index}" for index in range(segment.unit_count)]
    rejoined = " ".join(segment.translated_text.replace("【MK:zh】", "").split())
    assert rejoined == " ".join(span.text.split()), "sub-translations did not merge back in order"
    assert span.paragraph_index == 0


def test_spans_that_share_a_paragraph_index_keep_their_relative_order():
    one_paragraph = " ".join(PARAGRAPHS * 4)  # over the parser's 1200 character span cap
    store, paper_id, spans = build_store([one_paragraph])
    assert len(spans) > 1
    assert {span.paragraph_index for span in spans} == {0}

    client = MarkerClient()
    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert [segment.evidence_id for segment in task.segments] == [span.id for span in spans]
    order_of_first_sight = list(dict.fromkeys(unit_id.split("#")[0] for unit_id in client.requested_unit_ids))
    assert order_of_first_sight == [span.id for span in spans], "spans of one paragraph were reordered"
    assert all(span.translated_text for span in spans)


def test_one_paragraph_failing_leaves_the_others_intact_and_marks_partial():
    store, paper_id, spans = build_store()
    client = MarkerClient(blank_paragraphs=(1,))

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == ProcessingStatus.PARTIAL.value
    assert task.progress == {
        "requested": 4,
        "completed": 3,
        "failed": 1,
        "pending": 0,
        "skipped_existing": 0,
    }
    failed = task.segments[1]
    assert failed.error.code == codes.EMPTY_RESULT
    assert failed.error.retryable is True
    assert failed.error.details["paragraph_index"] == 1
    assert spans[1].translated_text is None
    assert spans[1].translation_status == "failed"
    assert all(span.translated_text for index, span in enumerate(spans) if index != 1)
    assert task.error is None
    assert any("retry" in warning for warning in task.warnings)


def test_retry_asks_only_for_the_failed_paragraph_and_keeps_the_others():
    store, paper_id, spans = build_store()
    client = MarkerClient(blank_paragraphs=(1,))
    service = TranslationService(store, client)
    partial = service.start(paper_id, box_id=BOX, target_language="zh")
    survivors = {
        segment.evidence_id: segment.translated_text
        for segment in partial.segments
        if segment.processing_status == "completed"
    }
    calls_before = client.batch_count

    retried = service.retry(partial.id)

    assert retried.id == partial.id
    assert retried.processing_status == ProcessingStatus.COMPLETED.value
    assert retried.progress["skipped_existing"] == 3
    assert [unit.paragraph_index for unit in client.last_request().units] == [1]
    assert client.batch_count == calls_before + 1
    for evidence_id, text in survivors.items():
        assert retried.segment(evidence_id).translated_text == text
        assert store.span_in_box(evidence_id, BOX).translated_text == text
    assert retried.segment(spans[1].id).translated_text is not None
    assert not any("翻译失败" in warning for warning in retried.warnings)


def test_retry_of_a_finished_task_changes_nothing_and_calls_no_model():
    store, paper_id, spans = build_store()
    client = MarkerClient()
    service = TranslationService(store, client)
    done = service.start(paper_id, box_id=BOX, target_language="zh")
    calls = client.batch_count

    again = service.retry(done.id)

    assert again.processing_status == ProcessingStatus.COMPLETED.value
    assert client.batch_count == calls
    assert any("没有需要重试" in warning for warning in again.warnings)


def test_a_completed_paragraph_is_never_re_translated_or_overwritten():
    store, paper_id, spans = build_store()
    first = MarkerClient()
    translate_paper(store, first, paper_id, box_id=BOX, target_language="zh")
    stored = {span.id: span.translated_text for span in spans}
    second = MarkerClient()

    again = translate_paper(store, second, paper_id, box_id=BOX, target_language="zh")

    assert second.batch_count == 0
    assert again.progress["skipped_existing"] == len(spans)
    assert again.processing_status == "completed"
    assert {span.id: span.translated_text for span in spans} == stored
    assert any("未重复调用模型" in warning for warning in again.warnings)


def test_total_failure_is_reported_failed_without_a_faked_empty_success():
    store, paper_id, spans = build_store()
    client = RaisingClient(TranslationError(codes.CLIENT_FAILED, details={"http_status": 503}))

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == ProcessingStatus.FAILED.value
    assert task.error.code == codes.NO_USABLE_OUTPUT
    assert task.error.retryable is True
    assert task.error.details["segment_codes"] == [codes.CLIENT_FAILED]
    assert all(segment.processing_status == "failed" for segment in task.segments)
    assert all(span.translated_text is None for span in spans)
    payload = translation_response(task)["data"]
    assert payload and payload["translation_task"]["segments"], "retry entry point must survive"


def test_a_missing_translation_client_fails_loudly():
    store, paper_id, spans = build_store()

    task = translate_paper(store, None, paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == "failed"
    assert task.segments[0].error.code == codes.CLIENT_UNAVAILABLE
    assert task.segments[0].error.details == {"reason": "AttributeError"}
    assert all(span.translated_text is None for span in spans)


def test_an_untranslated_answer_is_never_recorded_as_a_translation():
    store, paper_id, spans = build_store()
    client = UntranslatedClient(truncate_first=True)

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == "failed"
    assert {segment.error.code for segment in task.segments} == {
        codes.OUTPUT_SUSPECT_LENGTH,
        codes.OUTPUT_NOT_TRANSLATED,
    }
    assert all(span.translated_text is None for span in spans)


def test_no_target_language_is_rejected_before_any_model_call():
    store, paper_id, spans = build_store()
    client = MarkerClient()

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="  ")

    assert task.processing_status == "failed"
    assert task.error.code == codes.TARGET_LANGUAGE_REQUIRED
    assert task.segments == []
    assert client.batch_count == 0
    response = translation_response(task)
    assert response["data"] is None
    assert response["processing_status"] == "failed"


def test_an_unsupported_target_language_is_rejected_with_the_supported_list():
    store, paper_id, spans = build_store()
    client = MarkerClient()

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="fr")

    assert task.error.code == codes.UNSUPPORTED_TARGET_LANGUAGE
    assert task.error.details["supported"] == ["zh", "en"]
    assert client.batch_count == 0


def test_a_paper_from_another_box_is_not_visible():
    store, paper_id, spans = build_store()
    client = MarkerClient()

    task = translate_paper(store, client, paper_id, box_id=OTHER_BOX, target_language="zh")

    assert task.error.code == codes.PAPER_NOT_FOUND
    assert client.batch_count == 0


def test_translating_a_chinese_paper_into_chinese_is_refused():
    store, paper_id, spans = build_store([CHINESE_PARAGRAPH])

    task = translate_paper(store, MarkerClient(), paper_id, box_id=BOX, target_language="zh")

    assert task.error.code == codes.TARGET_EQUALS_SOURCE
    assert task.error.details["source_language"] == "zh"


def test_an_existing_translation_in_another_language_is_preserved():
    store, paper_id, spans = build_store()
    keep = "【历史译文·ja】平衡时间约为 120 分钟。"
    spans[1].translated_text = keep
    spans[1].translated_language = "ja"
    spans[1].translation_status = "completed"

    task = translate_paper(store, MarkerClient(), paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == ProcessingStatus.PARTIAL.value
    segment = task.segments[1]
    assert segment.error.code == codes.LANGUAGE_CONFLICT
    assert segment.error.retryable is False
    assert segment.error.details["existing_language"] == "ja"
    assert spans[1].translated_text == keep
    assert spans[1].translated_language == "ja"
    assert all(span.translated_text for index, span in enumerate(spans) if index != 1)


def test_overwrite_existing_is_an_explicit_replacement():
    store, paper_id, spans = build_store()
    spans[0].translated_text = "【历史译文·ja】" + PARAGRAPHS[0]
    spans[0].translated_language = "ja"
    spans[0].translation_status = "completed"

    task = translate_paper(
        store, MarkerClient(), paper_id, box_id=BOX, target_language="zh", overwrite_existing=True
    )

    assert task.processing_status == "completed"
    assert spans[0].translated_language == "zh"
    assert not spans[0].translated_text.startswith("【历史译文")


def test_only_the_requested_evidence_ids_are_translated():
    store, paper_id, spans = build_store()
    chosen = [spans[0].id, spans[2].id]

    task = translate_paper(
        store, MarkerClient(), paper_id, box_id=BOX, target_language="zh", evidence_ids=chosen
    )

    assert [segment.evidence_id for segment in task.segments] == [spans[0].id, spans[2].id]
    assert spans[1].translated_text is None
    assert spans[3].translated_text is None


def test_unknown_evidence_ids_are_reported_and_not_sent():
    store, paper_id, spans = build_store()
    client = MarkerClient()

    task = translate_paper(
        store, client, paper_id, box_id=BOX, target_language="zh", evidence_ids=["no-such-span"]
    )

    assert task.processing_status == "failed"
    assert task.error.code == codes.NO_CONTENT
    assert any("不属于该论文" in warning for warning in task.warnings)
    assert client.batch_count == 0


def test_an_undetermined_source_language_stays_null():
    store, paper_id, spans = build_store()
    for span in spans:
        span.language = None
    store.paper_of(paper_id).language = None
    client = MarkerClient()

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert task.source_language is None
    assert all(segment.source_language is None for segment in task.segments)
    assert all(unit.source_language is None for request in client.requests for unit in request.units)


def test_translation_never_rewrites_the_parse_status_of_the_paper():
    store, paper_id, spans = build_store()
    paper = store.paper_of(paper_id)
    before = (paper.processing_status, list(paper.warnings), paper.title, paper.created_at)

    translate_paper(store, MarkerClient(), paper_id, box_id=BOX, target_language="zh")

    assert (paper.processing_status, list(paper.warnings), paper.title, paper.created_at) == before
    assert paper.updated_at >= before[3], "the record must not look older than its translation"


def test_progress_hook_sees_processing_snapshots_then_a_terminal_state():
    store, paper_id, spans = build_store()
    seen: list[tuple[str, dict[str, int]]] = []

    service = TranslationService(
        store,
        MarkerClient(),
        settings=TranslationSettings(max_batch_chars=170, max_batch_units=1),
        progress_hook=lambda task: seen.append((task.processing_status, copy.deepcopy(task.progress))),
    )
    task = service.start(paper_id, box_id=BOX, target_language="zh")

    assert [state for state, _ in seen][0] == "processing"
    assert seen[0][1]["pending"] > 0
    assert [state for state, _ in seen][-1] == task.processing_status
    completed_counts = [snapshot["completed"] for _, snapshot in seen]
    assert completed_counts == sorted(completed_counts)
    assert len(seen) > 2, "no intermediate progress was reported"


def test_a_placeholder_can_not_hide_its_client_kind_behind_a_nicer_name():
    store, paper_id, spans = build_store()

    task = translate_paper(store, MarkerClient(), paper_id, box_id=BOX, target_language="zh")

    assert task.client_kind == "dev_placeholder"
    assert PLACEHOLDER_WARNING in task.warnings


def test_a_client_that_does_not_declare_itself_fake_is_believed_at_its_word():
    store, paper_id, spans = build_store()

    task = translate_paper(store, UntranslatedClient(), paper_id, box_id=BOX, target_language="zh")

    assert task.client_kind == "untranslated"
    assert PLACEHOLDER_WARNING not in task.warnings


def test_the_dev_placeholder_is_flagged_in_every_task():
    from labbox.translation.dev_client import DevPlaceholderClient

    store, paper_id, spans = build_store()

    task = translate_paper(store, DevPlaceholderClient(), paper_id, box_id=BOX, target_language="zh")

    assert task.client_kind == "dev_placeholder"
    assert PLACEHOLDER_WARNING in task.warnings
    assert task.processing_status == "completed"


def test_a_saved_task_can_be_retried_after_reloading_both_objects():
    store, paper_id, spans = build_store()
    client = MarkerClient(blank_paragraphs=(2,))
    service = TranslationService(store, client)
    partial = service.start(paper_id, box_id=BOX, target_language="zh")

    reloaded = task_from_dict(partial.to_dict())
    fresh_service = TranslationService(store, MarkerClient())
    retried = fresh_service.retry(reloaded)

    assert retried.id == partial.id
    assert retried.processing_status == "completed"
    assert retried.progress["skipped_existing"] == 3
    assert [unit.paragraph_index for unit in fresh_service.client.requests[0].units] == [2]


def test_duplicate_answers_are_refused_without_rewriting_the_store():
    store, paper_id, spans = build_store()
    client = MarkerClient(mutate=duplicate_first)

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language="zh")

    assert task.processing_status == "failed"
    assert task.segments[0].error.code == codes.MAPPING_MISMATCH
    assert all(span.translated_text is None for span in spans)


@pytest.mark.parametrize(
    "target,expected_code",
    [
        ("", codes.TARGET_LANGUAGE_REQUIRED),
        ("fr", codes.UNSUPPORTED_TARGET_LANGUAGE),
    ],
)
def test_request_validation_never_reaches_the_model(target, expected_code):
    store, paper_id, spans = build_store()
    client = MarkerClient()

    task = translate_paper(store, client, paper_id, box_id=BOX, target_language=target)

    assert task.error.code == expected_code
    assert client.batch_count == 0
    assert all(span.translation_status is None for span in spans)


def test_user_facing_messages_never_leak_paths_or_credentials():
    store, paper_id, spans = build_store()

    class _Leaking:
        client_name = "leaking"

        def translate(self, request):
            raise RuntimeError(
                "request to https://api.example.com/v1 failed with key sk-secret "
                "while reading D:/secrets/provider.json"
            )

    task = translate_paper(store, _Leaking(), paper_id, box_id=BOX, target_language="zh")

    blob = str(task.to_dict())
    assert "sk-secret" not in blob
    assert "api.example.com" not in blob
    assert "D:/" not in blob and "provider.json" not in blob
    assert task.segments[0].error.code == codes.CLIENT_UNAVAILABLE
