"""보관 작업: python -m klb retention [--dry-run]  (TECH_SPEC 12장 '보관')

한 트랜잭션에서 세 가지를 한다. 기간 값은 policy.RETENTION_* (서비스 결정 값).
  1. excluded 기사 삭제        : status = 'excluded' 이고 수집(collected_at) 14일 지남
                                (candidate_article 연결은 ON DELETE CASCADE로 함께 지워진다)
  2. rss_desc 비우기 (NULL)    : 수집 30일 지난 기사의 처리용 description
  3. batch_run 삭제           : 시작(started_at) 90일 지난 실행 기록

- 기준 시각은 DB의 now() (UTC). 몇 번을 다시 실행해도 결과가 같다.
- --dry-run: 바뀔 건수만 센다 (SELECT만, DB 변경 없음).
- 실제 실행이면 batch_run에 job_name = 'retention' 한 줄 (item_count = 바뀐 행 합계).
- 지운 기사가 피드에 남아 있으면 다시 저장될 수 있어, 수집 단계에서 13일 넘은 항목을 저장하지 않는다
  (policy.MAX_ITEM_AGE). 이 규칙을 켠 뒤에 자동 실행에 붙인다 (12/12 1단계 판정 이후).

종료 코드: DB 접속 실패·처리 중 오류면 1.
"""

from __future__ import annotations

from newscore import batchlog, store

from klb import policy
from klb.settings import get_settings

JOB_NAME = "retention"

# (이름, 건수 세기 SQL, 실행 SQL, 기간 일수). 기간은 %(days)s 로 넘긴다.
# 세기 SQL과 실행 SQL의 where 조건은 같아야 한다 (테스트가 확인).
STEPS: list[tuple[str, str, str, int]] = [
    (
        "excluded 기사 삭제",
        "select count(*) from klb.article"
        " where status = 'excluded' and collected_at < now() - make_interval(days => %(days)s)",
        "delete from klb.article"
        " where status = 'excluded' and collected_at < now() - make_interval(days => %(days)s)",
        policy.RETENTION_EXCLUDED_DAYS,
    ),
    (
        "rss_desc 비우기",
        "select count(*) from klb.article"
        " where rss_desc is not null and collected_at < now() - make_interval(days => %(days)s)",
        "update klb.article set rss_desc = null"
        " where rss_desc is not null and collected_at < now() - make_interval(days => %(days)s)",
        policy.RETENTION_RSS_DESC_DAYS,
    ),
    (
        "batch_run 삭제",
        "select count(*) from klb.batch_run"
        " where started_at < now() - make_interval(days => %(days)s)",
        "delete from klb.batch_run"
        " where started_at < now() - make_interval(days => %(days)s)",
        policy.RETENTION_BATCH_RUN_DAYS,
    ),
]


def apply_steps(conn, dry_run: bool) -> list[tuple[str, int, int]]:
    """각 단계를 실행(또는 건수만 세기)하고 (이름, 기간 일수, 건수)를 돌려준다. 커밋은 호출하는 쪽에서."""
    results = []
    with conn.cursor() as cur:
        for name, count_sql, run_sql, days in STEPS:
            if dry_run:
                cur.execute(count_sql, {"days": days})
                n = cur.fetchone()[0]
            else:
                cur.execute(run_sql, {"days": days})
                n = cur.rowcount
            results.append((name, days, n))
    return results


def run_retention(dry_run: bool = False) -> int:
    """보관 작업 전체 실행. 반환값은 종료 코드."""
    settings = get_settings()
    if not settings.database_url:
        print("KLB_DATABASE_URL이 없습니다. .env 파일(로컬)이나 GitHub Secrets를 확인하세요.")
        return 1
    try:
        conn = store.connect(settings.database_url, application_name="klb-retention")
    except Exception as e:
        print(f"DB 접속 실패: {type(e).__name__}: {e}")
        return 1

    with conn:
        if dry_run:
            conn.read_only = True
        run_id = None
        if not dry_run:
            run_id = batchlog.start_batch_run(conn, policy.SCHEMA, JOB_NAME)
            conn.commit()
        try:
            results = apply_steps(conn, dry_run)
            if dry_run:
                conn.rollback()
            else:
                total = sum(n for _, _, n in results)
                batchlog.finish_batch_run(conn, policy.SCHEMA, run_id, "success", item_count=total)
                conn.commit()
        except Exception as e:
            conn.rollback()
            if run_id is not None:
                batchlog.finish_batch_run(conn, policy.SCHEMA, run_id, "failed",
                                          error_msg=f"{type(e).__name__}: {e}"[:500])
                conn.commit()
            print(f"보관 작업 실패: {type(e).__name__}: {e}")
            return 1

    prefix = "DRY-RUN " if dry_run else ""
    for name, days, n in results:
        print(f"  {prefix}{name} ({days}일 지남): {n}건" + (" (대상, DB 변경 없음)" if dry_run else ""))
    print(f"{prefix}보관 작업 끝: 합계 {sum(n for _, _, n in results)}건")
    return 0
