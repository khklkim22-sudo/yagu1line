"""사건 묶기 판정 테스트 (2단계 4회차). DB·API 없이 가짜 판정기로 시험한다."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from newscore.llm import LlmError
from processor.cluster import (OVERSEAS, Clusterer, Story, article_teams, judge_prompt,
                               make_llm_judge)
from processor.similarity import TfidfModel, compile_cluster_rules

RULES = compile_cluster_rules({
    "window_hours": 24, "assign_threshold": 0.45, "ai_threshold": 0.08, "max_candidates": 8,
    "idf_days": 7, "llm_model": "claude-haiku-5-5", "llm_effort": "low", "llm_max_tokens": 2048,
})
T0 = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)

TITLES = [
    "‘KS MVP’ 구자욱, 삼성 떠나 SSG로 ‘8년-308억 원’",
    "구자욱 SSG행, 8년 308억 원 FA 계약",
    "8년 308억 초대박 베팅…FA 최대어 구자욱의 선택은 SSG",
    "‘샐러리캡 놓고 대립’ MLB, 역대 5번째 직장폐쇄",
    "KIA 박재현은 아직 배가 고프다",
    "노시환 한화 잔류 확정",
]
MODEL = TfidfModel(TITLES)


class FakeJudge:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def __call__(self, title, candidates):
        self.calls.append((title, candidates))
        if self.error:
            raise self.error
        return self.answer, 100, 20


def test_비슷한_제목은_바로_묶는다():
    c = Clusterer(RULES, MODEL)
    d1 = c.process(1, TITLES[0], T0)
    d2 = c.process(2, TITLES[1], T0 + timedelta(hours=1))
    assert d1.action == "new" and d2.action == "assign"
    assert d2.story_key == d1.story_key
    s = c.stories[0]
    assert s.article_ids == [1, 2] and s.last_at == T0 + timedelta(hours=1) and s.headline == TITLES[0]
    assert s.teams == {"SAMSUNG", "SSG"}


def test_관련없는_제목은_새_사건():
    c = Clusterer(RULES, MODEL)
    c.process(1, TITLES[0], T0)
    d = c.process(2, TITLES[4], T0)
    assert d.action == "new" and len(c.stories) == 2


def test_시간창_밖이면_후보가_아니다():
    c = Clusterer(RULES, MODEL)
    c.process(1, TITLES[0], T0)
    d = c.process(2, TITLES[1], T0 + timedelta(hours=25))
    assert d.action == "new"


def ai_band_clusterer(judge):
    """첫 기사 1건이 있는 상태에서, 점수가 AI 구간에 드는 제목을 찾아 돌려준다."""
    c = Clusterer(RULES, MODEL, judge=judge)
    c.process(1, TITLES[0], T0)
    vec = MODEL.vector(TITLES[2])
    score = c.stories[0].score(vec)
    assert RULES.ai_threshold <= score < RULES.assign_threshold, score
    return c


def test_AI가_같은_사건이라고_하면_붙인다():
    judge = FakeJudge(answer=0)
    c = ai_band_clusterer(judge)
    d = c.process(2, TITLES[2], T0 + timedelta(hours=2))
    assert d.action == "ai_assign" and d.story_key == c.stories[0].key
    assert judge.calls[0] == (TITLES[2], [[TITLES[0]]])
    assert (c.tokens_in, c.tokens_out) == (100, 20)


def test_AI가_없다고_하면_새_사건():
    c = ai_band_clusterer(FakeJudge(answer=None))
    d = c.process(2, TITLES[2], T0)
    assert d.action == "ai_new" and len(c.stories) == 2


def test_AI_실패면_보류():
    c = ai_band_clusterer(FakeJudge(error=LlmError("잘림")))
    d = c.process(2, TITLES[2], T0)
    assert d.action == "pending" and d.story_key is None and not d.clustered
    assert "잘림" in d.note and len(c.stories) == 1


def test_판정기가_없으면_AI_판정_필요로_표시():
    c = ai_band_clusterer(None)
    d = c.process(2, TITLES[2], T0)
    assert d.action == "ai_needed" and len(c.stories) == 2


def test_기존_사건도_후보가_된다():
    s = Story(key=7, headline=TITLES[0], rep_article_id=1, first_at=T0, last_at=T0,
              titles=[TITLES[0]], vectors=[MODEL.vector(TITLES[0])])
    c = Clusterer(RULES, MODEL, [s])
    d = c.process(2, TITLES[1], T0)
    assert d.action == "assign" and d.story_key == 7


def test_해외야구_태그():
    assert article_teams(TITLES[3]) == (OVERSEAS,)
    assert article_teams(TITLES[5]) == ("HANWHA",)
    assert article_teams("[포토] 힘찬 피칭") == ()


def test_판정_질문():
    p = judge_prompt("새 제목", [["가", "나"], ["다"]])
    assert "새 기사: 새 제목" in p and "1. 가 / 나" in p and "2. 다" in p


# --- Claude 판정기 (가짜 클라이언트) ---------------------------------------------

def fake_client(text):
    resp = SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                           usage=SimpleNamespace(input_tokens=50, output_tokens=10), model="claude-haiku-5-5",
                           _request_id="req")
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: resp))


@pytest.mark.parametrize("text, expected", [('{"match": 2, "reason": "r"}', 1), ('{"match": 0, "reason": "r"}', None)])
def test_판정기_번호_변환(text, expected):
    judge = make_llm_judge(fake_client(text), RULES)
    assert judge("t", [["a"], ["b"]]) == (expected, 50, 10)


@pytest.mark.parametrize("text", ['{"match": 3, "reason": "r"}', '{"match": -1, "reason": "r"}',
                                  '{"match": true, "reason": "r"}'])
def test_판정기_범위_밖은_오류(text):
    with pytest.raises(LlmError):
        make_llm_judge(fake_client(text), RULES)("t", [["a"], ["b"]])
