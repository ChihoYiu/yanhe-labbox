from __future__ import annotations

import json

import pytest

import labbox.translation.llm_client as llm
from labbox.translation.client import SourceUnit, TranslationRequest
from labbox.translation.errors import CLIENT_UNAVAILABLE, TranslationError


class FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _request() -> TranslationRequest:
    return TranslationRequest(
        batch_id="batch-1",
        target_language="zh",
        units=[
            SourceUnit(
                unit_id="unit-1",
                evidence_id="span-1",
                paragraph_index=0,
                text="Batch adsorption experiments were performed.",
            )
        ],
    )


def test_translation_maps_unit_ids(monkeypatch):
    content = {
        "translations": [
            {"unit_id": "unit-1", "text": "进行了批量吸附实验。"}
        ]
    }
    monkeypatch.setattr(
        llm.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse(
            200,
            {
                "choices": [
                    {"message": {"content": json.dumps(content, ensure_ascii=False)}}
                ]
            },
        ),
    )
    client = llm.OpenAICompatibleTranslationClient(api_key="test-key")
    response = client.translate(_request())
    assert response.units[0].unit_id == "unit-1"
    assert response.units[0].text == "进行了批量吸附实验。"


def test_translation_timeout_is_retryable(monkeypatch):
    def fail(*args, **kwargs):
        raise llm.httpx.TimeoutException("timeout")

    monkeypatch.setattr(llm.httpx, "post", fail)
    client = llm.OpenAICompatibleTranslationClient(api_key="test-key")
    with pytest.raises(TranslationError) as caught:
        client.translate(_request())
    assert caught.value.code == CLIENT_UNAVAILABLE
    assert caught.value.retryable is True


def test_translation_client_from_env_without_key(monkeypatch):
    monkeypatch.delenv("LABBOX_LLM_API_KEY", raising=False)
    assert llm.client_from_env() is None
