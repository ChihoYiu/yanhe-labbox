"""OpenAI-compatible translation client for the reading flow.

Same provider contract as the QA client: the service keeps paragraph mapping,
length and language validation; this module only turns the batch into a JSON
translation request and back.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from .client import (
    SourceUnit,
    TranslatedUnit,
    TranslationRequest,
    TranslationResponse,
)
from .errors import CLIENT_FAILED, CLIENT_UNAVAILABLE, TranslationError

_SYSTEM_RULES = """你是学术论文翻译引擎。
逐段翻译用户给出的文本，保持段落编号 unit_id 不变。
只输出 JSON 对象：{"translations":[{"unit_id":"...","text":"译文"}]}。
要求：不增删内容，不解释，不改写数字、单位、变量名和公式；术语按领域惯例翻译；
译文必须是目标语言，不要输出原文或代码围栏。"""


def _normalise_base_url(value: str) -> str:
    base = (value or "").strip().rstrip("/")
    if not base:
        base = "https://api.deepseek.com"
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/chat/completions"


class OpenAICompatibleTranslationClient:
    """Batch paragraph translation through an OpenAI-compatible endpoint."""

    is_placeholder = False

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-flash",
        timeout: float = 120.0,
        temperature: float = 0.1,
        max_tokens: int = 8192,
    ) -> None:
        self.api_key = api_key
        self.endpoint = _normalise_base_url(base_url)
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.client_name = model

    def translate(self, request: TranslationRequest) -> TranslationResponse:
        if not self.api_key:
            raise TranslationError(
                CLIENT_UNAVAILABLE,
                message="翻译模型未配置密钥，本段未翻译。",
                retryable=False,
            )
        units = request.units
        if not units:
            return TranslationResponse(units=[])
        material = "\n\n".join(
            f"unit_id={unit.unit_id}\n原文：{unit.text}" for unit in units
        )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _SYSTEM_RULES},
                {
                    "role": "user",
                    "content": (
                        f"目标语言：{request.target_language}\n"
                        f"请翻译以下 {len(units)} 段，逐段保留 unit_id：\n\n{material}"
                    ),
                },
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        try:
            response = httpx.post(
                self.endpoint,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
                trust_env=False,
            )
        except httpx.TimeoutException:
            raise TranslationError(
                CLIENT_UNAVAILABLE,
                message="翻译模型响应超时，本段未翻译，请稍后重试。",
                retryable=True,
            ) from None
        except httpx.HTTPError:
            raise TranslationError(
                CLIENT_UNAVAILABLE,
                message="翻译模型服务暂时不可用，本段未翻译，请稍后重试。",
                retryable=True,
            ) from None

        if response.status_code >= 400:
            code = (
                CLIENT_UNAVAILABLE
                if response.status_code >= 500 or response.status_code == 429
                else CLIENT_FAILED
            )
            raise TranslationError(
                code,
                details={"status": response.status_code},
                retryable=code == CLIENT_UNAVAILABLE,
            )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise TranslationError(
                CLIENT_FAILED,
                message="翻译模型返回了无法解析的内容，本段未翻译。",
                details={"reason": "invalid_response"},
            ) from None

        payload_obj = self._parse_json(content)
        raw_units = payload_obj.get("translations") or payload_obj.get("units") or []
        if not isinstance(raw_units, list):
            raise TranslationError(
                CLIENT_FAILED,
                message="翻译模型返回的 translations 结构不合法，本段未翻译。",
                details={"reason": "units_not_list"},
            )
        by_id = {unit.unit_id: unit for unit in units}
        by_index = {str(index): unit for index, unit in enumerate(units)}
        translated: list[TranslatedUnit] = []
        for item in raw_units:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if text is None:
                text = item.get("translation")
            unit_id = item.get("unit_id") or item.get("id")
            index = item.get("index")
            target: SourceUnit | None = None
            if unit_id is not None:
                target = by_id.get(str(unit_id))
            if target is None and index is not None:
                target = by_index.get(str(index))
            translated.append(
                TranslatedUnit(
                    text=None if text is None else str(text),
                    unit_id=target.unit_id if target else None,
                    index=int(index) if str(index).isdigit() else None,
                )
            )
        return TranslationResponse(
            units=translated,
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
            raise TranslationError(
                CLIENT_FAILED,
                message="翻译模型没有返回 JSON，本段未翻译。",
                details={"reason": "not_json"},
            )
        try:
            parsed = json.loads(text[start : end + 1])
        except ValueError:
            raise TranslationError(
                CLIENT_FAILED,
                message="翻译模型返回的 JSON 无法解析，本段未翻译。",
                details={"reason": "invalid_json"},
            ) from None
        if not isinstance(parsed, dict):
            raise TranslationError(
                CLIENT_FAILED,
                message="翻译模型返回的不是 JSON 对象，本段未翻译。",
                details={"reason": "not_object"},
            )
        return parsed


def client_from_env() -> OpenAICompatibleTranslationClient | None:
    api_key = (os.environ.get("LABBOX_LLM_API_KEY") or "").strip()
    if not api_key:
        return None
    return OpenAICompatibleTranslationClient(
        api_key=api_key,
        base_url=os.environ.get("LABBOX_LLM_BASE_URL", "https://api.deepseek.com"),
        model=os.environ.get(
            "LABBOX_LLM_TRANSLATION_MODEL",
            os.environ.get("LABBOX_LLM_MODEL", "deepseek-flash"),
        ),
        timeout=float(os.environ.get("LABBOX_LLM_TRANSLATION_TIMEOUT", "120") or 120),
        temperature=float(os.environ.get("LABBOX_LLM_TEMPERATURE", "0.1") or 0.1),
    )
