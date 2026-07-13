"""OpenRouter용 ChatOpenAI 서브클래스.

일반 ChatOpenAI는 OpenAI 표준 스키마에 없는 OpenRouter의 `reasoning` 필드를
변환 과정에서 버린다. 여기서는 비스트리밍(_create_chat_result)과
스트리밍(_convert_chunk_to_generation_chunk) 두 경로를 후킹해 reasoning을
AIMessage.additional_kwargs["reasoning_content"]로 보존한다.

주의: langchain-openai의 private 메서드에 의존하므로 버전 업그레이드 시
동작 확인 필요 (1.3.x 기준으로 작성).
"""

from __future__ import annotations

from typing import Any

import openai
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class ChatOpenRouter(ChatOpenAI):
    """OpenRouter 전용 ChatOpenAI. reasoning 필드를 additional_kwargs로 보존한다."""

    def __init__(self, *, reasoning: dict | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("base_url", OPENROUTER_BASE_URL)
        if reasoning is not None:
            extra_body = dict(kwargs.pop("extra_body", None) or {})
            extra_body.setdefault("reasoning", reasoning)
            kwargs["extra_body"] = extra_body
        super().__init__(**kwargs)

    def _create_chat_result(
        self,
        response: dict | openai.BaseModel,
        generation_info: dict | None = None,
    ) -> ChatResult:
        result = super()._create_chat_result(response, generation_info)
        raw = response if isinstance(response, dict) else response.model_dump()
        for gen, choice in zip(result.generations, raw.get("choices") or []):
            reasoning = (choice.get("message") or {}).get("reasoning")
            if reasoning:
                gen.message.additional_kwargs["reasoning_content"] = reasoning
        return result

    def _convert_chunk_to_generation_chunk(
        self,
        chunk: dict,
        default_chunk_class: type,
        base_generation_info: dict | None,
    ) -> ChatGenerationChunk | None:
        gen_chunk = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        if gen_chunk is None:
            return None
        choices = chunk.get("choices") or []
        reasoning = (choices[0].get("delta") or {}).get("reasoning") if choices else None
        if reasoning:
            # additional_kwargs는 chunk 병합 시 문자열 concat으로 누적된다
            gen_chunk.message.additional_kwargs["reasoning_content"] = reasoning
        return gen_chunk
