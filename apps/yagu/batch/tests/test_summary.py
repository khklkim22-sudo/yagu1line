"""사건 한 줄 요약 (2단계 10회차, processor/summary.py) — API·DB 없이."""

from datetime import datetime, timedelta, timezone

import pytest

from processor.summary import (SummaryArticle, SummaryStory, check_summary, compile_summary_rules,
                               load_summary_rules, longest_common_run, pick_articles, summarize_story,
                               summary_prompt)

UTC = timezone.utc
RULES = compile_summary_rules({"target_chars": 60, "max_chars": 80, "max_titles": 4,
                               "copy_chars": 15, "desc_chars": 20,
                               "photo_prefixes": ["[포토]", "[사진]"]})


def art(i, title, desc=None):
    return SummaryArticle(i, title, "매체", datetime(2026, 12, 5, 12, 0, tzinfo=UTC) + timedelta(minutes=i), desc)


def story(n=3, desc=None):
    titles = [f"원태인 삼성 잔류 확정 소식 {i}번째 기사" for i in range(n)]
    return SummaryStory(1, n, titles[0], "SAMSUNG", [art(i, t, desc) for i, t in enumerate(titles)])


# --- 규칙 파일 ---

def test_real_rules_file_loads():
    r = load_summary_rules()
    assert r.target_chars <= r.max_chars <= 200


@pytest.mark.parametrize("raw", [
    {"target_chars": 60, "max_chars": 80, "max_titles": 8, "copy_chars": 15, "photo_prefixes": ["[포토]"]},  # 빠짐
    {"target_chars": 90, "max_chars": 80, "max_titles": 8, "copy_chars": 15, "desc_chars": 200, "photo_prefixes": ["[포토]"]},  # 목표 > 최대
    {"target_chars": 60, "max_chars": 250, "max_titles": 8, "copy_chars": 15, "desc_chars": 200, "photo_prefixes": ["[포토]"]},  # varchar(200) 초과
    {"target_chars": 60, "max_chars": 80, "max_titles": 1, "copy_chars": 15, "desc_chars": 200, "photo_prefixes": ["[포토]"]},
    {"target_chars": 60, "max_chars": 80, "max_titles": 8, "copy_chars": 0, "desc_chars": 200, "photo_prefixes": ["[포토]"]},
])
def test_bad_rules_rejected(raw):
    with pytest.raises(ValueError):
        compile_summary_rules(raw)


# --- 입력 ---

def test_pick_articles_keeps_first_and_recent():
    arts = [art(i, f"t{i}") for i in range(10)]
    assert [a.article_id for a in pick_articles(arts, 4)] == [0, 7, 8, 9]
    assert len(pick_articles(arts[:3], 4)) == 3


def test_prompt_shows_desc_only_when_asked():
    desc = "설명이 아주 길게 이어지는 문장입니다 그리고 더 깁니다"
    s = story(2, desc=desc)
    assert "설명:" not in summary_prompt(s, RULES, use_desc=False)
    p = summary_prompt(s, RULES, use_desc=True)
    assert "설명: " + desc[:20] in p
    assert "더 깁니다" not in p      # desc_chars(20)에서 자른다


def test_prompt_says_when_articles_were_cut():
    p = summary_prompt(story(6), RULES, use_desc=False)
    assert "기사 6건 중 4건" in p


# --- 검사 ---

def test_longest_common_run_ignores_spaces():
    assert longest_common_run("원태인 삼성 잔류", "원태인삼성잔류 확정") == 7
    assert longest_common_run("", "abc") == 0


def test_check_summary_rules():
    src = ["'푸른 피 그 자체' 원태인, 삼성 남는다→류현진 넘어 투수 최고 대우 예약"]
    assert check_summary("원태인이 삼성과 계약해 잔류할 전망이다.", src, RULES) is None
    assert "비어" in check_summary("  ", src, RULES)
    assert "한 줄" in check_summary("첫 줄\n둘째 줄", src, RULES)
    assert "최대 80자" in check_summary("가" * 81, src, RULES)
    assert "재현" in check_summary("원태인, 삼성 남는다→류현진 넘어 투수 최고 대우를 받는다.", src, RULES)


# --- 요약 흐름 ---

def fake_ask(answers):
    calls = []

    def ask(system, user):
        calls.append(user)
        a = answers[len(calls) - 1]
        if isinstance(a, Exception):
            raise a
        return {"reason": "공통 사실", "summary": a}, 100, 20

    return ask, calls


def test_summarize_ok_first_try():
    ask, calls = fake_ask(["원태인이 삼성에 남기로 하며 대형 계약이 예상된다."])
    r = summarize_story(story(), ask, RULES, use_desc=False)
    assert r.summary.startswith("원태인") and r.attempts == 1 and r.first_problem is None
    assert (r.tokens_in, r.tokens_out) == (100, 20)
    assert len(calls) == 1


def test_summarize_retries_once_with_problem():
    copied = "원태인 삼성 잔류 확정 소식 0번째 기사"   # 공백 빼고 16자 = 제목 그대로
    ask, calls = fake_ask([copied, "원태인이 삼성 잔류를 택한 것으로 알려졌다."])
    r = summarize_story(story(), ask, RULES, use_desc=False)
    assert r.summary == "원태인이 삼성 잔류를 택한 것으로 알려졌다."
    assert r.attempts == 2 and "재현" in r.first_problem
    assert "직전에 쓴 요약" in calls[1] and "문제:" in calls[1]
    assert r.tokens_in == 200


def test_summarize_gives_up_after_second_failure():
    ask, _ = fake_ask(["가" * 90, "나" * 90])
    r = summarize_story(story(), ask, RULES, use_desc=False)
    assert r.summary is None and r.attempts == 2
    assert "최대 80자" in r.problem and r.rejected == "나" * 90


def test_summarize_catches_call_error():
    ask, _ = fake_ask([RuntimeError("인증 실패")])
    r = summarize_story(story(), ask, RULES, use_desc=False)
    assert r.summary is None and r.error == "RuntimeError: 인증 실패"


def test_desc_counts_for_copy_check_only_when_used():
    desc = "삼성 라이온즈 원태인이 비FA 다년 계약을 맺었다"
    s = story(2, desc=desc)
    copied = "삼성라이온즈원태인이비FA다년계약을 맺었다."
    ask, _ = fake_ask([copied])
    assert summarize_story(s, ask, RULES, use_desc=False).summary is not None   # 설명을 안 넘기면 검사 대상 아님
    ask, _ = fake_ask([copied, copied])
    r = summarize_story(s, ask, RULES, use_desc=True)
    assert r.summary is None and "재현" in r.problem


# --- 12/6 보완: 한 문장 검사, 사진 기사만 모인 사건 건너뛰기 ---

def test_check_summary_one_sentence():
    assert "한 문장" in check_summary("원태인이 잔류했다. 구단 발표는 아직이다.", [], RULES)
    assert check_summary("페덱은 평균자책점 2.95를 기록한 투수로 지바롯데에 입단했다.", [], RULES) is None   # 소수점은 문장 끝 아님
    assert check_summary("원태인이 삼성에 남는다", [], RULES) is None                                         # 마침표 없어도 됨


def test_photo_only_story_skipped_without_call():
    s = SummaryStory(9, 2, "[포토] 역투하는 오승환", "", [art(0, "[포토] 역투하는 오승환"), art(1, " [사진] 오승환 포옹")])
    ask, calls = fake_ask([])
    r = summarize_story(s, ask, RULES, use_desc=False)
    assert r.skipped and r.summary is None and r.attempts == 0 and calls == []


def test_mixed_photo_story_is_summarized():
    s = SummaryStory(9, 2, "[포토] 6대6 무승부", "", [art(0, "[포토] 6대6 무승부"), art(1, "한일 레전드 6-6 무승부")])
    ask, calls = fake_ask(["한일 레전드 경기가 6대6 무승부로 끝났다."])
    r = summarize_story(s, ask, RULES, use_desc=False)
    assert r.skipped is None and r.summary and len(calls) == 1


def test_rules_need_photo_prefixes():
    with pytest.raises(ValueError):
        compile_summary_rules({"target_chars": 60, "max_chars": 80, "max_titles": 8, "copy_chars": 15,
                               "desc_chars": 200, "photo_prefixes": [""]})
