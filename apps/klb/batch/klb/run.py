"""klb 수집 실행: python -m klb collect [--dry-run] [--feed-id N]

공통 수집 루프는 newscore.pipeline.run_collect가 하고,
여기서는 klb 설정(policy.py)을 넘기고 종료 코드를 정한다.

종료 코드: 연속 실패가 ALERT_FAIL_COUNT회 이상인 피드가 있거나 DB 접속이 안 되면 1
          → GitHub Actions가 실패로 표시하고 메일로 알려 준다.
"""

from __future__ import annotations

from newscore import pipeline, store

from klb import policy
from klb.settings import get_settings


def build_options(settings, dry_run: bool = False, feed_id: int | None = None) -> pipeline.CollectOptions:
    return pipeline.CollectOptions(
        max_desc_len=policy.MAX_DESC_LEN,
        default_tz=policy.DEFAULT_TZ,
        url_rules=policy.url_rules(),
        alert_fail_count=policy.ALERT_FAIL_COUNT,
        due_grace=policy.DUE_GRACE,           # due_feed_ids가 있으면 newscore 기본 판정에는 쓰이지 않음
        user_agent=settings.user_agent,
        timeout=settings.timeout,
        due_feed_ids=policy.due_feed_ids,     # league_window 주기 (TECH_SPEC 4-2)
        max_future=policy.MAX_FUTURE,
        dry_run=dry_run,
        feed_id=feed_id,
    )


def run_collect(dry_run: bool = False, feed_id: int | None = None) -> int:
    """수집 전체 실행. 반환값은 종료 코드."""
    settings = get_settings()
    if not settings.database_url:
        print("KLB_DATABASE_URL이 없습니다. .env 파일(로컬)이나 GitHub Secrets를 확인하세요.")
        return 1

    try:
        conn = store.connect(settings.database_url, application_name="klb-collector")
    except Exception as e:
        print(f"DB 접속 실패: {type(e).__name__}: {e}")
        return 1

    with conn:
        blocked = policy.load_blocklist(conn)
        conn.rollback()
        if blocked:
            print(f"차단 도메인 {len(blocked)}개")
        options = build_options(settings, dry_run=dry_run, feed_id=feed_id)
        result = pipeline.run_collect(conn, policy.SCHEMA, policy.make_classify(blocked), options=options)
    return result.exit_code
