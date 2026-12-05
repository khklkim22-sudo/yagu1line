"""klb 보관 작업(TECH_SPEC 12장)과 수집 시 오래된 항목 제외 규칙 테스트. DB 없이 실행한다."""

from datetime import datetime, timedelta, timezone

import pytest
from newscore.parse import Item

from klb import policy, retention

NOW = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)


def make_item(published_at, url="https://www.marca.com/a"):
    return Item(url=url, title="t", desc=None, published_at=published_at, source_name="매체",
                source_url=None, lang=None, feed_id=36)


# --- 보관 기간 값 ---------------------------------------------------------------

def test_보관_기간_값():
    assert policy.RETENTION_EXCLUDED_DAYS == 14     # TECH_SPEC 12장
    assert policy.RETENTION_RSS_DESC_DAYS == 30
    assert policy.RETENTION_BATCH_RUN_DAYS == 90
    assert policy.MAX_ITEM_AGE == timedelta(days=13)  # 12/5 결정


def test_수집_최대_나이는_excluded_보관기간보다_짧다():
    # 같거나 길면 지운 기사가 피드에서 다시 저장된다
    assert policy.MAX_ITEM_AGE < timedelta(days=policy.RETENTION_EXCLUDED_DAYS)


# --- 보관 SQL ----------------------------------------------------------------------

def _where(q: str) -> str:
    return q.split(" where ", 1)[1]


@pytest.mark.parametrize("name, count_sql, run_sql, days", retention.STEPS)
def test_세기와_실행의_조건이_같다(name, count_sql, run_sql, days):
    assert _where(count_sql) == _where(run_sql)
    assert count_sql.startswith("select count(*) from klb.")
    assert "%(days)s" in run_sql and days > 0


def test_excluded만_삭제한다():
    name, _, run_sql, days = retention.STEPS[0]
    assert run_sql.startswith("delete from klb.article")
    assert "status = 'excluded'" in run_sql
    assert days == policy.RETENTION_EXCLUDED_DAYS


def test_rss_desc는_지우지_않고_null로_바꾼다():
    _, _, run_sql, days = retention.STEPS[1]
    assert run_sql.startswith("update klb.article set rss_desc = null")
    assert days == policy.RETENTION_RSS_DESC_DAYS


def test_batch_run_삭제():
    _, _, run_sql, days = retention.STEPS[2]
    assert run_sql.startswith("delete from klb.batch_run")
    assert days == policy.RETENTION_BATCH_RUN_DAYS


# --- 수집 시 오래된 항목 제외 (classify) ---------------------------------------------

@pytest.mark.parametrize("age, expected", [
    (timedelta(days=1), "keep"),
    (timedelta(days=12, hours=23), "keep"),
    (timedelta(days=13, minutes=1), "exclude"),
    (timedelta(days=400), "exclude"),           # MLB.com 피드의 몇 년 전 항목
])
def test_오래된_항목은_저장하지_않는다(age, expected):
    classify = policy.make_classify(set(), now=NOW, max_age=policy.MAX_ITEM_AGE)
    assert classify(make_item(NOW - age)) == expected


def test_발행_시각이_없으면_저장한다():
    classify = policy.make_classify(set(), now=NOW, max_age=policy.MAX_ITEM_AGE)
    assert classify(make_item(None)) == "keep"


def test_차단_도메인은_나이와_상관없이_exclude():
    classify = policy.make_classify({"marca.com"}, now=NOW, max_age=policy.MAX_ITEM_AGE)
    assert classify(make_item(NOW)) == "exclude"


def test_스위치가_꺼져_있으면_오래된_항목도_저장(monkeypatch):
    monkeypatch.setattr(policy, "MAX_ITEM_AGE_ENABLED", False)
    classify = policy.make_classify(set(), now=NOW)
    assert classify(make_item(NOW - timedelta(days=400))) == "keep"


def test_스위치를_켜면_기본_나이를_쓴다(monkeypatch):
    monkeypatch.setattr(policy, "MAX_ITEM_AGE_ENABLED", True)
    classify = policy.make_classify(set(), now=NOW)
    assert classify(make_item(NOW - timedelta(days=14))) == "exclude"
    assert classify(make_item(NOW - timedelta(days=1))) == "keep"


def test_지금은_스위치가_꺼져_있다():
    # 1단계 7일 측정(12/5~12/12) 동안 수집 규칙을 바꾸지 않는다. 12/12 판정 뒤 True로 바꾸고 이 테스트도 고친다.
    assert policy.MAX_ITEM_AGE_ENABLED is False
