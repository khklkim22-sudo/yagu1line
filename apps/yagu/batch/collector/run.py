"""야구한줄 수집 실행: python -m collector run [--dry-run] [--feed-id N]

공통 수집 루프는 newscore.pipeline.run_collect가 하고,
여기서는 야구한줄 설정(policy.py)을 넘기고 종료 코드를 정한다.

종료 코드: 연속 실패가 ALERT_FAIL_COUNT회 이상인 피드가 있거나 DB 접속이 안 되면 1
          → GitHub Actions가 실패로 표시하고 메일로 알려 준다.
"""

from __future__ import annotations

from newscore import pipeline, store

from collector import policy
from collector.settings import get_settings


def build_options(settings, dry_run: bool = False, feed_id: int | None = None) -> pipeline.CollectOptions:
    return pipeline.CollectOptions(
        max_desc_len=policy.MAX_DESC_LEN,
        default_tz=policy.KST,
        url_rules=policy.url_rules(),
        alert_fail_count=policy.ALERT_FAIL_COUNT,
        due_grace=policy.DUE_GRACE,
        user_agent=settings.user_agent,
        timeout=settings.timeout,
        feed_extra_columns=policy.FEED_EXTRA_COLUMNS,
        dry_run=dry_run,
        feed_id=feed_id,
    )


def run_collect(dry_run: bool = False, feed_id: int | None = None) -> int:
    """수집 전체 실행. 반환값은 종료 코드."""
    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. .env 파일(로컬)이나 GitHub Secrets를 확인하세요.")
        return 1

    try:
        conn = store.connect(settings.database_url, application_name="yagu1line-collector")
    except Exception as e:
        print(f"DB 접속 실패: {type(e).__name__}: {e}")
        return 1

    options = build_options(settings, dry_run=dry_run, feed_id=feed_id)
    with conn:
        result = pipeline.run_collect(conn, settings.db_schema, policy.classify, options=options)
    return result.exit_code
