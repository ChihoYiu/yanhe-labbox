"""OpenAI-compatible answer client for grounded box Q&A.

The service still owns retrieval, grounding and citations; this module only turns a
``AnswerRequest`` into a chat-completions call and normalises the JSON draft back
into ``ClaimDraft`` objects. Provider text (URLs, keys, quota messages) never
reaches the UI: failures are reduced to stable ``AnswerError`` codes.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from .client import AnswerClient, AnswerDraft, AnswerRequest, ClaimDraft
from .errors import ANSWER_CLIENT_EMPTY, ANSWER_CLIENT_FAILED, ANSWER_CLIENT_UNAVAILABLE, AnswerError

_JSON_SCHEMA = """{
  "claims": [
    {
      "kind": "paper_fact | synthesis | suggestion | box_record",
      "text": "结论句，必须能在资料原文中找到依据",
      "evidence_ids": ["资料中给出的 source_id"],
      "quotes": ["逐字来自资料原文的片段"]
    }
  ],
  "unanswered": ["资料不足以回答的部分"]
}"""

_SYSTEM_RULES = """你是一个严格的课题盒子证据问答引擎。
只能使用用户提供的盒内资料回答；不得使用模型记忆、领域常识或资料之外的内容。
每一条 claim 都必须附带资料中给出的 source_id，并给出逐字来自资料的 quote。
claim.text 只写结论本身，不要在 text 中写 [1]、[2]、“资料[2]报告”或任何资料编号前缀；编号只放在 evidence_ids。
claim.text 尽量复用资料原文的词语和数字，不要改写成同义句或加入评价性措辞。
资料之间的数值或结论冲突时，分别陈述，不要合并或指定正确答案。
资料不足的部分写入 unanswered，不要猜测。
只输出一个 JSON 对象，不要 Markdown、不要解释、不要代码围栏。"""


def _normalise_base_url(value: str) -> str:
    base = (value or "").strip().rstrip("/")
    if not base:
        base = "https://api.deepseek.com"
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/chat/completions"


def _source_blocks(request: AnswerRequest) -> str:
    blocks: list[str] = []
    for index, source in enumerate(request.sources, start=1):
        label = source.label or source.source_id
        locator = source.locator or "位置未知"
        card = (
            f"｜卡片字段：{source.card.locator()}"
            if getattr(source, "card", None) is not None
            else ""
        )
        blocks.append(
            f"[{index}] source_id={source.source_id}｜{source.source_type}｜"
            f"{label}｜{locator}{card}\n原文：{source.text}"
        )
    return "\n\n".join(blocks) or "（本次没有可用资料）"


class OpenAICompatibleAnswerClient:
    """Chat-completions implementation of the ``AnswerClient`` protocol."""

    is_placeholder = False

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-flash",
        timeout: float = 90.0,
        temperature: float = 0.1,
        max_tokens: int = 4096,
    ) -> None:
        self.api_key = api_key
        self.endpoint = _normalise_base_url(base_url)
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.client_name = model

    def answer(self, request: AnswerRequest) -> AnswerDraft:
        if not self.api_key:
            raise AnswerError(
                ANSWER_CLIENT_UNAVAILABLE,
                message="问答模型未配置密钥，本次没有生成回答。",
                retryable=False,
            )

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _SYSTEM_RULES},
                {
                    "role": "user",
                    "content": (
                        f"{request.instruction()}\n\n"
                        f"以下是本次允许使用的资料：\n{_source_blocks(request)}\n\n"
                        f"用户问题：{request.question}\n\n"
                        f"请严格按以下 JSON 结构输出（evidence_ids 用上面的 source_id；"
                        f"text 不要写资料编号）：\n{_JSON_SCHEMA}"
                    ),
                },
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            response = httpx.post(
                self.endpoint,
                headers=headers,
                json=payload,
                timeout=self.timeout,
                trust_env=False,
            )
        except httpx.TimeoutException:
            raise AnswerError(
                ANSWER_CLIENT_UNAVAILABLE,
                message="问答模型响应超时，本次没有生成回答，请稍后重试。",
                retryable=True,
            ) from None
        except httpx.HTTPError:
            raise AnswerError(
                ANSWER_CLIENT_UNAVAILABLE,
                message="问答模型服务暂时不可用，本次没有生成回答，请稍后重试。",
                retryable=True,
            ) from None

        if response.status_code >= 400:
            code = (
                ANSWER_CLIENT_UNAVAILABLE
                if response.status_code >= 500 or response.status_code == 429
                else ANSWER_CLIENT_FAILED
            )
            raise AnswerError(
                code,
                details={"status": response.status_code},
                retryable=code == ANSWER_CLIENT_UNAVAILABLE,
            )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise AnswerError(
                ANSWER_CLIENT_FAILED,
                message="问答模型返回了无法解析的内容，本次没有生成回答。",
                details={"reason": "invalid_response"},
            ) from None

        payload_obj = self._parse_json(content)
        claims_raw = payload_obj.get("claims") or []
        if not isinstance(claims_raw, list):
            raise AnswerError(
                ANSWER_CLIENT_FAILED,
                message="问答模型返回的 claims 结构不合法，本次没有生成回答。",
                details={"reason": "claims_not_list"},
            )

        label_to_id = {
            str(index): source.source_id
            for index, source in enumerate(request.sources, start=1)
        }
        claims: list[ClaimDraft] = []
        for item in claims_raw:
            if not isinstance(item, dict):
                continue
            raw_ids = item.get("evidence_ids") or item.get("evidence_id") or []
            if isinstance(raw_ids, str):
                raw_ids = [raw_ids]
            evidence_ids = [
                label_to_id.get(str(value).strip("[] "), str(value))
                for value in raw_ids
            ]
            quotes = item.get("quotes") or []
            if isinstance(quotes, str):
                quotes = [quotes]
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            claims.append(
                ClaimDraft(
                    kind=str(item.get("kind") or "paper_fact"),
                    text=text,
                    evidence_ids=evidence_ids,
                    quotes=[None if quote is None else str(quote) for quote in quotes],
                )
            )

        unanswered = payload_obj.get("unanswered") or []
        if isinstance(unanswered, str):
            unanswered = [unanswered]
        if not claims and not unanswered:
            raise AnswerError(ANSWER_CLIENT_EMPTY)
        return AnswerDraft(
            claims=claims,
            unanswered=[str(item) for item in unanswered],
            notes=f"chat-completions:{self.model}",
        )

    @staticmethod
    def _parse_json(content: Any) -> dict[str, Any]:
        text = str(content or "").strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise AnswerError(
                ANSWER_CLIENT_FAILED,
                message="回答模型本次没有返回可解析的结果，本次没有生成回答，可以重试。",
                details={"reason": "not_json"},
            )
        try:
            parsed = json.loads(text[start : end + 1])
        except ValueError:
            raise AnswerError(
                ANSWER_CLIENT_FAILED,
                message="回答模型本次返回的结果无法解析，本次没有生成回答，可以重试。",
                details={"reason": "invalid_json"},
            ) from None
        if not isinstance(parsed, dict):
            raise AnswerError(
                ANSWER_CLIENT_FAILED,
                message="回答模型本次返回的结果结构不完整，本次没有生成回答，可以重试。",
                details={"reason": "not_object"},
            )
        return parsed


def client_from_env() -> AnswerClient | None:
    """Build the real client when the backend has an API key configured."""

    api_key = (os.environ.get("LABBOX_LLM_API_KEY") or "").strip()
    if not api_key:
        return None
    return OpenAICompatibleAnswerClient(
        api_key=api_key,
        base_url=os.environ.get("LABBOX_LLM_BASE_URL", "https://api.deepseek.com"),
        model=os.environ.get("LABBOX_LLM_MODEL", "deepseek-flash"),
        timeout=float(os.environ.get("LABBOX_LLM_TIMEOUT", "90") or 90),
        temperature=float(os.environ.get("LABBOX_LLM_TEMPERATURE", "0.1") or 0.1),
    )
