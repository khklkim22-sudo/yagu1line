"""newscore.llm 테스트: 실제 API를 부르지 않고 가짜 클라이언트로 시험한다."""

from types import SimpleNamespace

import pytest

from newscore.llm import LlmError, ask_json

SCHEMA = {"type": "object", "properties": {"same": {"type": "boolean"}},
          "required": ["same"], "additionalProperties": False}


def block(type_, text=None):
    return SimpleNamespace(type=type_, text=text)


def response(content, stop_reason="end_turn", usage=None, stop_details=None):
    usage = usage or SimpleNamespace(input_tokens=120, output_tokens=30,
                                     cache_read_input_tokens=0, cache_creation_input_tokens=None)
    return SimpleNamespace(content=content, stop_reason=stop_reason, usage=usage,
                           stop_details=stop_details, model="claude-haiku-5-5", _request_id="req_test")


class FakeClient:
    def __init__(self, resp):
        self.resp = resp
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.resp


def call(client, **kw):
    args = dict(model="claude-haiku-5-5", system="s", user="u", schema=SCHEMA, max_tokens=1024)
    args.update(kw)
    return ask_json(client, **args)


def test_정상_JSON():
    client = FakeClient(response([block("text", '{"same": true}')]))
    r = call(client, effort="low")
    assert r.data == {"same": True}
    assert (r.tokens_in, r.tokens_out) == (120, 30)
    assert r.model == "claude-haiku-5-5" and r.request_id == "req_test"
    sent = client.calls[0]
    assert sent["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}, "effort": "low"}
    assert sent["messages"] == [{"role": "user", "content": "u"}]
    assert "temperature" not in sent                    # Haiku 5.5는 sampling 값을 받지 않는다


def test_effort를_안_주면_보내지_않는다():
    client = FakeClient(response([block("text", '{"same": false}')]))
    call(client)
    assert "effort" not in client.calls[0]["output_config"]


def test_thinking_블록이_먼저_와도_text를_찾는다():
    client = FakeClient(response([block("thinking", ""), block("text", '{"same": false}')]))
    assert call(client).data == {"same": False}


def test_캐시_토큰도_입력에_더한다():
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=100,
                            cache_creation_input_tokens=20)
    client = FakeClient(response([block("text", '{"same": true}')], usage=usage))
    assert call(client).tokens_in == 130


@pytest.mark.parametrize("resp, msg", [
    (response([], stop_reason="refusal", stop_details=SimpleNamespace(category="cyber")), "거부"),
    (response([block("thinking", "")], stop_reason="max_tokens"), "잘림"),
    (response([block("thinking", "")]), "text 블록이 없음"),
    (response([block("text", "같은 소식입니다")]), "JSON이 아님"),
    (response([block("text", "[1, 2]")]), "객체가 아님"),
])
def test_쓸_수_없는_응답은_LlmError(resp, msg):
    with pytest.raises(LlmError, match=msg):
        call(FakeClient(resp))
