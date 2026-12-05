"""klb 실행 옵션 테스트: newscore에 klb 정책 값이 그대로 넘어가는지."""

from klb import policy
from klb.run import build_options
from klb.settings import Settings


def test_newscore에_klb_정책_값을_넘긴다():
    opt = build_options(Settings(database_url=None, user_agent="ua", timeout=7.0), dry_run=True, feed_id=3)
    assert opt.max_desc_len == 200 and opt.default_tz == policy.DEFAULT_TZ
    assert opt.alert_fail_count == 5 and opt.max_future == policy.MAX_FUTURE
    assert opt.due_feed_ids is policy.due_feed_ids
    assert opt.user_agent == "ua" and opt.timeout == 7.0
    assert opt.dry_run is True and opt.feed_id == 3
    assert opt.feed_extra_columns == ()          # klb 전용 feed 컬럼은 수집 단계에서 쓰지 않음
    assert "ocid" in opt.url_rules["exact"]      # TECH_SPEC 6장 규칙 파일


def test_UA가_없으면_klb_기본값(monkeypatch):
    from klb.settings import get_settings
    monkeypatch.delenv("KLB_USER_AGENT", raising=False)
    monkeypatch.setenv("KLB_USER_AGENT", "")
    assert get_settings().user_agent == "klb-briefing-collector/0.1"
