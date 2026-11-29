from __future__ import annotations

import json

import pytest

import labbox.qa.llm_client as llm
from labbox.qa.client import AnswerRequest
from labbox.qa.errors import ANSWER_CLIENT_UNAVAILABLE, AnswerError
from labbox.qa.sources import RetrievedSource


class FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _request() -> AnswerRequest:
    return AnswerRequest(
        box_id="box-1",
        question="去除率是多少？",
        answer_type="box_qa",
        sources=[
            RetrievedSource(
                source_type="paper_span",
                source_id="span-1",
                box_id="box-1",
                text="平衡吸附量为 46.2 mg/g，去除率为 92%。",
                paper_id="paper-1",
                label="吸附实验",
                locator="段落 3",
            )
        ],
    )


def test_answer_maps_bracket_labels_to_source_ids(monkeypatch):
    content = {
        "claims": [
            {
                "kind": "paper_fact",
                "text": "去除率为 92%。",
                "evidence_ids": ["[1]"],
                "quotes": ["去除率为 92%"],
            }
        ],
        "unanswered": [],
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
    client = llm.OpenAICompatibleAnswerClient(api_key="test-key", model="deepseek-flash")
    draft = client.answer(_request())
    assert draft.claims[0].evidence_ids == ["span-1"]
    assert draft.claims[0].text == "去除率为 92%。"
    assert draft.notes == "chat-completions:deepseek-flash"


def test_answer_surfaces_rate_limit_as_unavailable(monkeypatch):
    monkeypatch.setattr(
        llm.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse(429, {"error": {"message": "rate limited"}}),
    )
    client = llm.OpenAICompatibleAnswerClient(api_key="test-key")
    with pytest.raises(AnswerError) as caught:
        client.answer(_request())
    assert caught.value.code == ANSWER_CLIENT_UNAVAILABLE
    assert "rate limited" not in caught.value.message


def test_client_from_env_is_none_without_key(monkeypatch):
    monkeypatch.delenv("LABBOX_LLM_API_KEY", raising=False)
    assert llm.client_from_env() is None
