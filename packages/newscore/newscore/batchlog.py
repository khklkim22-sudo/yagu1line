"""batch_run 기록: 작업 시작·종료, 처리 건수, 오류, 토큰 사용량.

status 값은 서비스 스키마의 CHECK와 맞아야 한다.
  야구한줄: running / success / not_modified / failed  (migrations 003·004)
  계약 차이는 docs/newscore-contract.md 참고.
"""

from __future__ import annotations

from psycopg import sql

from newscore.store import table


def start_batch_run(conn, schema: str, job_name: str, feed_id: int | None = None) -> int:
    """'running' 행을 넣고 run_id를 돌려준다. 커밋은 호출하는 쪽에서 한다."""
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("insert into {} (job_name, feed_id, status) values (%s, %s, 'running') returning run_id")
               .format(table(schema, "batch_run")),
            (job_name, feed_id),
        )
        return cur.fetchone()[0]


def finish_batch_run(conn, schema: str, run_id: int, status: str, *,
                     item_count: int | None = None, error_msg: str | None = None,
                     tokens_in: int | None = None, tokens_out: int | None = None) -> None:
    """종료 시각·상태·건수·오류를 기록한다. 토큰 값은 LLM 작업(요약 등)에서만 넘긴다."""
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("""
            update {}
               set ended_at = now(), status = %s, item_count = %s, error_msg = %s,
                   tokens_in = %s, tokens_out = %s
             where run_id = %s
            """).format(table(schema, "batch_run")),
            (status, item_count, error_msg, tokens_in, tokens_out, run_id),
        )
