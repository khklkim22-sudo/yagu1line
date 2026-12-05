"""Claude API 호출 (공통): JSON 스키마로 답을 받아 dict로 돌려준다.

서비스(야구한줄 묶기 판정·요약, klb 요약)가 함께 쓴다. 이 모듈은 "보내고 받아서 검사"만 한다.
- 모델·effort·max_tokens는 기본값 없이 서비스가 넘긴다 (CLAUDE.md 4: 원칙과 직결되는 값은 서비스가 정한다).
- 구조화 출력(output_config.format = json_schema)으로 형식이 맞는 JSON을 받는다.
- 재시도는 SDK 기본값을 쓴다 (429·5xx·연결 오류를 지수 백오프로 2회).
- 모델이 거부(stop_reason = refusal)하거나 출력이 잘리면(max_tokens) LlmError.
- 응답의 토큰 수(입력·출력)를 돌려준다. 하루 상한은 베타 테스트 이후 정한다 (2026-12-05 사용자 결정).

anthropic 패키지는 선택 설치 항목이다: pip install -e packages/newscore[llm] (서비스 requirements.txt에서 버전 고정).
이 모듈은 newscore/__init__에서 불러오지 않으므로, 수집만 하는 배치는 anthropic 없이 돈다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


class LlmError(Exception):
    """응답을 쓸 수 없음 (거부, 잘림, JSON 아님). 호출한 쪽은 이 건을 건너뛰고 다음에 다시 할 수 있다."""


@dataclass(frozen=True)
class LlmResult:
    data: dict[str, Any]     # 스키마에 맞는 JSON
    tokens_in: int           # 입력 토큰 (캐시 읽기·쓰기 포함)
    tokens_out: int          # 출력 토큰 (생각 토큰 포함)
    model: str               # 실제로 답한 모델
    request_id: str | None   # 문제 보고용


def make_client(api_key: str | None = None, *, timeout: float = 60.0):
    """Anthropic 클라이언트. api_key가 없으면 SDK가 ANTHROPIC_API_KEY 또는 `ant auth login` 프로필을 찾는다."""
    import anthropic

    return anthropic.Anthropic(api_key=api_key, timeout=timeout) if api_key else anthropic.Anthropic(timeout=timeout)


def ask_json(client, *, model: str, system: str, user: str, schema: dict[str, Any],
             max_tokens: int, effort: str | None = None) -> LlmResult:
    """질문 하나를 보내 schema에 맞는 JSON을 받는다.

    schema: JSON Schema (object, additionalProperties: false, required 포함)
    effort: low / medium / high … (None이면 모델 기본값). 생각 토큰도 max_tokens 안에서 쓰므로 여유를 둔다.
    """
    output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": schema}}
    if effort:
        output_config["effort"] = effort
    resp = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config=output_config,
    )
    request_id = getattr(resp, "_request_id", None)

    if resp.stop_reason == "refusal":
        details = getattr(resp, "stop_details", None)
        category = getattr(details, "category", None) if details else None
        raise LlmError(f"모델이 답을 거부함 (category={category}, request_id={request_id})")
    if resp.stop_reason == "max_tokens":
        raise LlmError(f"출력이 max_tokens({max_tokens})에서 잘림 — max_tokens를 늘리거나 effort를 낮춘다 "
                       f"(request_id={request_id})")

    # 생각(thinking) 블록이 앞에 올 수 있으므로 위치가 아니라 type으로 찾는다
    text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), None)
    if text is None:
        raise LlmError(f"text 블록이 없음 (stop_reason={resp.stop_reason}, request_id={request_id})")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LlmError(f"JSON이 아님: {e} (request_id={request_id})") from None
    if not isinstance(data, dict):
        raise LlmError(f"JSON 객체가 아님 (request_id={request_id})")

    usage = resp.usage
    tokens_in = (usage.input_tokens or 0) + (getattr(usage, "cache_read_input_tokens", 0) or 0) \
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
    return LlmResult(data=data, tokens_in=tokens_in, tokens_out=usage.output_tokens or 0,
                     model=getattr(resp, "model", model), request_id=request_id)
