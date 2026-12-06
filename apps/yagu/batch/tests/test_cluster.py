"""사건 묶기 판정 테스트 (2단계 4회차). DB·API 없이 가짜 판정기로 시험한다."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from newscore.llm import LlmError
from processor.cluster import (OVERSEAS, Clusterer, JudgeCandidate, OutOfRangeAnswer, Story, article_teams,
                               judge_prompt, make_llm_judge)
from processor.similarity import TfidfModel, compile_cluster_rules

RULES = compile_cluster_rules({
    "window_hours": 24, "max_story_hours": 36, "anchor_titles": 3, "merge_threshold": 0.08, "merge_max_candidates": 8, "merge_by_team": False, "assign_threshold": 0.45, "ai_threshold": 0.08, "max_candidates": 8,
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

    def __call__(self, title, published_at, candidates):
        self.calls.append((title, published_at, candidates))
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
    score = c.stories[0].score(vec, RULES.anchor_titles)
    assert RULES.ai_threshold <= score < RULES.assign_threshold, score
    return c


def test_AI가_같은_사건이라고_하면_붙인다():
    judge = FakeJudge(answer=0)
    c = ai_band_clusterer(judge)
    d = c.process(2, TITLES[2], T0 + timedelta(hours=2))
    assert d.action == "ai_assign" and d.story_key == c.stories[0].key
    assert judge.calls[0] == (TITLES[2], T0 + timedelta(hours=2), [JudgeCandidate(TITLES[0], T0, ())])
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


def test_판정_질문에_대표_제목과_시각():
    cands = [JudgeCandidate("대표가", T0, ("최근나", "최근다")), JudgeCandidate("대표라", T0 + timedelta(hours=1), ())]
    p = judge_prompt("새 제목", T0 + timedelta(hours=2), cands)
    assert "새 기사 (12-05 11:00 KST): 새 제목" in p
    assert "1. 대표 제목 (12-05 09:00 KST): 대표가" in p and "   최근 제목: 최근나 / 최근다" in p
    assert "2. 대표 제목 (12-05 10:00 KST): 대표라" in p and p.count("최근 제목") == 1


def test_판정용_사건_요약은_대표와_최근_2개():
    s = Story(key=1, headline="첫", rep_article_id=1, first_at=T0, last_at=T0, titles=["첫", "둘", "셋", "넷"])
    assert s.judge_view() == JudgeCandidate("첫", T0, ("넷", "셋"))
    one = Story(key=2, headline="첫", rep_article_id=1, first_at=T0, last_at=T0, titles=["첫"])
    assert one.judge_view().recent == ()


def test_점수는_처음_N개_기사로만_계산한다():
    """나중에 붙은 기사(4번째)와 똑같은 제목이 와도 사슬로 붙지 않는다 (6회차)."""
    titles = [TITLES[0], TITLES[1], TITLES[2], TITLES[4]]
    s = Story(key=1, headline=titles[0], rep_article_id=1, first_at=T0, last_at=T0,
              titles=titles, vectors=[MODEL.vector(x) for x in titles])
    v = MODEL.vector(TITLES[4])
    assert s.score(v, 4) == pytest.approx(1.0)
    assert s.score(v, 3) < RULES.ai_threshold


def test_첫_기사에서_수명이_지나면_후보가_아니다():
    """마지막 기사는 시간창 안이어도, 첫 기사에서 max_story_hours(36)가 지나면 새 사건 (6회차)."""
    s = Story(key=1, headline=TITLES[0], rep_article_id=1, first_at=T0, last_at=T0 + timedelta(hours=30),
              titles=[TITLES[0]], vectors=[MODEL.vector(TITLES[0])])
    c = Clusterer(RULES, MODEL, [s])
    assert c.process(2, TITLES[1], T0 + timedelta(hours=35)).action == "assign"
    c2 = Clusterer(RULES, MODEL, [Story(key=1, headline=TITLES[0], rep_article_id=1, first_at=T0,
                                       last_at=T0 + timedelta(hours=30), titles=[TITLES[0]],
                                       vectors=[MODEL.vector(TITLES[0])])])
    assert c2.process(2, TITLES[1], T0 + timedelta(hours=37)).action == "new"


# --- Claude 판정기 (가짜 클라이언트) ---------------------------------------------

def fake_client(text):
    resp = SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                           usage=SimpleNamespace(input_tokens=50, output_tokens=10), model="claude-haiku-5-5",
                           _request_id="req")
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: resp))


@pytest.mark.parametrize("text, expected", [('{"match": 2, "reason": "r"}', 1), ('{"match": 0, "reason": "r"}', None)])
def test_판정기_번호_변환(text, expected):
    judge = make_llm_judge(fake_client(text), RULES)
    assert judge("t", T0, [JudgeCandidate("a", T0, ()), JudgeCandidate("b", T0, ())]) == (expected, 50, 10)


@pytest.mark.parametrize("text", ['{"match": 3, "reason": "r"}', '{"match": -1, "reason": "r"}'])
def test_판정기_범위_밖은_OutOfRangeAnswer(text):
    with pytest.raises(OutOfRangeAnswer) as e:
        make_llm_judge(fake_client(text), RULES)("t", T0, [JudgeCandidate("a", T0, ()), JudgeCandidate("b", T0, ())])
    assert (e.value.tokens_in, e.value.tokens_out) == (50, 10)   # 이미 쓴 토큰도 센다


def test_판정기_정수가_아니면_LlmError():
    with pytest.raises(LlmError) as e:
        make_llm_judge(fake_client('{"match": true, "reason": "r"}'), RULES)("t", T0, [JudgeCandidate("a", T0, ())])
    assert not isinstance(e.value, OutOfRangeAnswer)


def test_AI_답이_범위_밖이면_새_사건():
    """12/6 article 51328: 후보 1개인데 2라고 답해 15분마다 보류·실패가 반복됨 → 새 사건으로 (사용자 결정 (가))."""
    c = ai_band_clusterer(FakeJudge(error=OutOfRangeAnswer("match 값이 범위 밖: 2 (후보 1개)", 40, 8)))
    d = c.process(2, TITLES[2], T0)
    assert d.action == "ai_bad" and d.clustered and len(c.stories) == 2
    assert "범위 밖" in d.note and (c.tokens_in, c.tokens_out) == (40, 8)


# --- 5회차: 저장 중 연결 끊김 대비, 판정 시간 재기 (processor/__main__.py) ---

import psycopg

from processor.__main__ import Saver, TimedJudge


class FakeConn:
    def __init__(self, name):
        self.name = name
        self.closed = False

    def close(self):
        self.closed = True


def make_saver(fail_times):
    """처음 fail_times번은 연결 끊김 오류를 내는 저장 함수로 Saver를 만든다."""
    calls = []
    new_conns = []

    def save(conn, *args):
        calls.append(conn.name)
        if len(calls) <= fail_times:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        return True

    def connect():
        c = FakeConn(f"new{len(new_conns) + 1}")
        new_conns.append(c)
        return c

    first = FakeConn("first")
    return Saver(connect, first, save, clock=lambda: 0.0), calls, first


def test_연결이_끊기면_새로_연결해_한번_다시_저장():
    saver, calls, first = make_saver(fail_times=1)
    assert saver.save("판정") is True
    assert calls == ["first", "new1"]
    assert first.closed and saver.conn.name == "new1" and saver.reconnects == 1


def test_다시_저장도_실패하면_오류를_올린다():
    saver, calls, _ = make_saver(fail_times=2)
    with pytest.raises(psycopg.OperationalError):
        saver.save("판정")
    assert calls == ["first", "new1"]


def test_연결이_멀쩡하면_다시_연결하지_않는다():
    saver, calls, _ = make_saver(fail_times=0)
    assert saver.save("판정") and saver.save("판정")
    assert calls == ["first", "first"] and saver.reconnects == 0


def test_판정_시간을_잰다_실패한_호출도():
    ticks = iter([0.0, 2.0, 10.0, 16.0])

    def judge(title, cands):
        if title == "실패":
            raise LlmError("x")
        return None, 1, 1

    tj = TimedJudge(judge, clock=lambda: next(ticks))
    assert tj("성공", []) == (None, 1, 1)
    with pytest.raises(LlmError):
        tj("실패", [])
    assert tj.calls == 2 and tj.seconds == 8.0 and tj.max_seconds == 6.0 and tj.avg_seconds == 4.0


def test_다시_묶기_시험은_dry_run에서만():
    """--replay를 --dry-run 없이 주면 DB에 쓰기 전에 거부한다 (6회차)."""
    from processor.__main__ import main
    with pytest.raises(SystemExit):
        main(["cluster", "--replay", "2026-12-01", "2026-12-03"])


# --- 7회차: 사건 합치기 (메모리 안에서만) ---

from processor.cluster import MergeGroup, Merger, apply_merges, make_llm_merge_judge, merge_prompt


def story(key, titles, first_at=T0, teams=()):
    return Story(key=key, headline=titles[0], rep_article_id=key, first_at=first_at, last_at=first_at,
                 titles=list(titles), vectors=[MODEL.vector(x) for x in titles], article_ids=[key],
                 teams=set(teams))


class FakeMergeJudge:
    """기준 사건 대표 제목 → 같은 소식으로 고를 후보 대표 제목들."""

    def __init__(self, same):
        self.same, self.calls = same, []

    def __call__(self, base, cands):
        self.calls.append((base.headline, [c.headline for c in cands]))
        want = self.same.get(base.headline, set())
        return [i for i, c in enumerate(cands) if c.headline in want], "이유", 30, 5


def test_합치기_후보는_점수_기준_구단_공유는_스위치():
    a = story(1, [TITLES[0]], teams={"SSG"})
    b = story(2, [TITLES[4]], teams={"SSG"})            # 제목 점수는 낮지만 구단 공유
    c = story(3, [TITLES[1]])                          # 구단 없음, 점수 높음
    d = story(4, [TITLES[5]], teams={"HANWHA"})        # 둘 다 아님
    assert [o.key for _, o in Merger(RULES).candidates(a, [a, b, c, d])] == [3]   # 기본: 구단 공유만으로는 후보 아님
    from dataclasses import replace
    keys = [o.key for _, o in Merger(replace(RULES, merge_by_team=True)).candidates(a, [a, b, c, d])]
    assert set(keys) == {2, 3} and keys[0] == 3        # 점수 높은 순


def test_합치기_후보는_첫_기사_36시간_안():
    a = story(1, [TITLES[0]])
    far = story(2, [TITLES[1]], first_at=T0 + timedelta(hours=37))
    near = story(3, [TITLES[2]], first_at=T0 + timedelta(hours=35))
    assert [o.key for _, o in Merger(RULES).candidates(a, [a, far, near])] == [3]


def test_전이로_묶지_않는다_한_사건은_한_묶음에만():
    """A가 B를 고르면 A·B는 한 묶음이고, B는 다시 기준·후보가 되지 않는다 → B=C여도 C는 따로 (12/5 146건 사고 방지).
    남는 사건 = 기사 많은 쪽 (같으면 먼저 생긴 쪽)."""
    a = story(1, [TITLES[0]])
    b = story(2, [TITLES[1], TITLES[2]], first_at=T0 + timedelta(hours=1))
    c = story(3, [TITLES[2]], first_at=T0 + timedelta(hours=2))
    judge = FakeMergeJudge({TITLES[0]: {TITLES[1]}, TITLES[1]: {TITLES[2]}})
    m = Merger(RULES, judge=judge)
    groups = m.plan([a, b, c], {1, 2, 3})
    assert groups == [MergeGroup(2, (1,))]
    assert [j.base_key for j in m.judgments] == [1] and m.judgments[0].picked_keys == (2,)
    assert judge.calls[0][1] == [TITLES[1], TITLES[2]]   # a의 후보는 b·c, c는 고르지 않음
    merged = apply_merges([a, b, c], groups)
    assert [s.key for s in merged] == [2, 3] and len(merged[0].titles) == 3 and merged[0].first_at == T0


def test_한_사건이_여러_후보를_고르면_모두_한_묶음():
    a = story(1, [TITLES[0]])
    b = story(2, [TITLES[1]], first_at=T0 + timedelta(hours=1))
    c = story(3, [TITLES[2]], first_at=T0 + timedelta(hours=2))
    m = Merger(RULES, judge=FakeMergeJudge({TITLES[0]: {TITLES[1], TITLES[2]}}))
    assert m.plan([a, b, c], {1, 2, 3}) == [MergeGroup(1, (2, 3))]


def test_기사_수가_같으면_먼저_생긴_사건으로():
    a = story(1, [TITLES[0]], first_at=T0 + timedelta(hours=1))
    b = story(2, [TITLES[1]], first_at=T0)
    groups = Merger(RULES, judge=FakeMergeJudge({TITLES[0]: {TITLES[1]}})).plan([a, b], {1})
    assert groups == [MergeGroup(2, (1,))]


def test_잠긴_사건은_합치기_후보도_기준도_아니다():
    """관리자가 검수했거나 게시·숨김인 사건(locked)은 자동 합치기에서 빠진다 (관리자 2회차, 설계 D5).
    판정 질문에도 넣지 않는다 (헛된 Claude 호출 방지)."""
    a = story(1, [TITLES[0]])
    b = story(2, [TITLES[1]], first_at=T0 + timedelta(hours=1))
    c = story(3, [TITLES[2]], first_at=T0 + timedelta(hours=2))
    b.locked = True
    judge = FakeMergeJudge({TITLES[0]: {TITLES[1], TITLES[2]}, TITLES[1]: {TITLES[0]}})
    m = Merger(RULES, judge=judge)
    assert m.plan([a, b, c], {1, 2, 3}) == [MergeGroup(1, (3,))]
    assert [call[1] for call in judge.calls] == [[TITLES[2]]]   # a의 후보에 b가 없다, b는 기준으로 질문하지 않는다
    assert [o.key for _, o in Merger(RULES).candidates(c, [a, b, c])] == [1]


def test_잠긴_사건만_남으면_질문하지_않는다():
    a, b = story(1, [TITLES[0]]), story(2, [TITLES[1]])
    a.locked = True
    m = Merger(RULES)
    assert m.plan([a, b], {1, 2}) == [] and m.asked == 0


def test_판정기가_없거나_실패하면_합치지_않는다():
    a, b = story(1, [TITLES[0]]), story(2, [TITLES[1]])
    m = Merger(RULES)
    assert m.plan([a, b], {1, 2}) == [] and m.asked == 2

    def broken(base, cands):
        raise LlmError("잘림")
    m2 = Merger(RULES, judge=broken)
    assert m2.plan([a, b], {1}) == [] and len(m2.failed) == 1


def test_합치기_질문():
    base = JudgeCandidate("구자욱 SSG 이적", T0, ())
    p = merge_prompt(base, [JudgeCandidate("구자욱 308억", T0, ("최근",))])
    assert "기준 사건:\n대표 제목 (12-05 09:00 KST): 구자욱 SSG 이적" in p
    assert "1. 대표 제목 (12-05 09:00 KST): 구자욱 308억" in p and "   최근 제목: 최근" in p


@pytest.mark.parametrize("text, expected", [('{"matches": [2, 1, 2], "reason": "r"}', [0, 1]),
                                            ('{"matches": [], "reason": "r"}', [])])
def test_합치기_판정기_번호_변환(text, expected):
    judge = make_llm_merge_judge(fake_client(text), RULES)
    cands = [JudgeCandidate("a", T0, ()), JudgeCandidate("b", T0, ())]
    assert judge(JudgeCandidate("x", T0, ()), cands) == (expected, "r", 50, 10)


@pytest.mark.parametrize("text", ['{"matches": [3], "reason": "r"}', '{"matches": [0], "reason": "r"}',
                                  '{"matches": 1, "reason": "r"}'])
def test_합치기_판정기_범위_밖은_오류(text):
    cands = [JudgeCandidate("a", T0, ()), JudgeCandidate("b", T0, ())]
    with pytest.raises(LlmError):
        make_llm_merge_judge(fake_client(text), RULES)(JudgeCandidate("x", T0, ()), cands)


def test_합치기_답은_이유를_먼저_쓴다():
    """구조화 출력은 속성 순서대로 쓴다 → 이유 먼저, 번호 나중 (12/5: 번호와 이유가 모순되던 문제)."""
    from processor.cluster import MERGE_SCHEMA, MERGE_SYSTEM
    assert list(MERGE_SCHEMA["properties"]) == ["reason", "matches"]
    assert "여파" not in MERGE_SYSTEM            # 합치기에서는 해설·여파로 합치지 않는다 (12/5 사용자 결정)


# --- 8회차: 합치기 DB 저장 (가짜 연결로 SQL 흐름만 시험) ---

from contextlib import nullcontext

from processor import store as cluster_store


class SqlConn:
    """execute 호출을 기록하는 가짜 연결. select ... for update에는 (번호, 상태, 검수 여부)를 돌려준다."""

    def __init__(self, statuses, reviewed=()):
        self.statuses, self.reviewed, self.sqls = statuses, set(reviewed), []

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=None):
        text = query.as_string(None) if hasattr(query, "as_string") else str(query)
        self.sqls.append(text)
        rows = [(sid, st, sid in self.reviewed) for sid, st in self.statuses.items()] if "for update" in text else []
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: None)


def test_합치기_저장_흐름():
    conn = SqlConn({10: "draft", 11: "draft", 12: "draft"})
    g = MergeGroup(10, (11, -1))
    assert cluster_store.save_merge(conn, "public", g, {-1: 12}) is None
    joined = " ".join(conn.sqls)
    assert "for update" in conn.sqls[0]
    assert "status = 'merged', merged_into" in joined and "article_count = a.n" in joined
    assert "delete" not in joined.lower()                     # 배치는 지우지 않는다 (12/5 사용자 결정)


def test_공개된_사건은_합치지_않는다():
    conn = SqlConn({10: "draft", 11: "published"})
    assert "draft가 아닌" in cluster_store.save_merge(conn, "public", MergeGroup(10, (11,)), {})
    assert len(conn.sqls) == 1                                 # 확인 select만, update 없음


def test_관리자가_검수한_사건은_합치지_않는다():
    """판정 뒤 저장 전에 관리자가 손댄 사건(reviewed_at) → 건너뜀 (관리자 2회차, 설계 D5)."""
    conn = SqlConn({10: "draft", 11: "draft"}, reviewed={11})
    assert "관리자가 검수한" in cluster_store.save_merge(conn, "public", MergeGroup(10, (11,)), {})
    assert len(conn.sqls) == 1


def test_DB에_없는_사건이면_건너뛴다():
    conn = SqlConn({})
    assert "저장되지 않은" in cluster_store.save_merge(conn, "public", MergeGroup(10, (-5,)), {})
    assert conn.sqls == []


def test_합치기_저장도_연결이_끊기면_다시_시도():
    saver, _, first = make_saver(fail_times=0)
    tries = []

    def merge(conn, x):
        tries.append(conn.name)
        if len(tries) == 1:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        return (conn.name, x)

    assert saver.run(merge, "묶음") == ("new1", "묶음")
    assert tries == ["first", "new1"] and first.closed and saver.reconnects == 1

# --- 9회차: Claude 판정 실패가 있으면 batch_run을 failed로 닫는다 (processor/__main__.py) ---

def test_judge_failure_summary_none_when_all_ok():
    from processor.__main__ import judge_failure_summary
    from processor.cluster import Decision
    ds = [Decision(1, "assign", 10, 0.6, ()), Decision(2, "ai_new", -1, 0.1, ())]
    assert judge_failure_summary(ds, []) is None


def test_judge_failure_summary_counts_pending_and_merge_failures():
    from processor.__main__ import judge_failure_summary
    from processor.cluster import Decision
    ds = [Decision(1, "assign", 10, 0.6, ()),
          Decision(32491, "pending", None, 0.4, (), note="AuthenticationError: invalid x-api-key"),
          Decision(3, "pending", None, 0.2, (), note="두 번째 오류")]
    msg = judge_failure_summary(ds, ["story 5: AuthenticationError: invalid x-api-key"])
    assert "판정 보류 2건" in msg
    assert "article 32491: AuthenticationError" in msg     # 첫 오류만
    assert "두 번째 오류" not in msg
    assert "합치기 판정 실패 1건" in msg
    assert judge_failure_summary([], ["x" * 2000]).__len__() <= 1000   # error_msg 길이 제한
