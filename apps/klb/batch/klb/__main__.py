"""명령줄 진입점: python -m klb <명령>

  python -m klb collect [--dry-run] [--feed-id N]
  python -m klb match   [--dry-run] [--limit N] [--recheck-excluded DAYS]
  python -m klb retention [--dry-run]
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    # 출력이 파일·파이프로 갈 때 한글 때문에 멈추지 않도록
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(prog="python -m klb", description="코리안리거 브리핑 배치")
    sub = parser.add_subparsers(dest="command", required=True)

    p_collect = sub.add_parser("collect", help="수집할 때가 된 활성 피드를 수집해 DB에 저장")
    p_collect.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 출력")
    p_collect.add_argument("--feed-id", type=int, help="이 피드만 수집 (수집 주기 무시)")

    p_match = sub.add_parser("match", help="new 기사에서 추적 선수를 찾아 연결하고 후보를 찾는다 (matched/candidate/excluded)")
    p_match.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 출력")
    p_match.add_argument("--limit", type=int, help="한 번에 처리할 기사 수 (기본 policy.MATCH_LIMIT)")
    p_match.add_argument("--recheck-excluded", type=int, metavar="DAYS",
                         help="new 대신 최근 DAYS일에 수집한 excluded 기사를 다시 본다 (별칭 추가·후보 승인 뒤 수동 실행)")

    p_ret = sub.add_parser("retention", help="보관 기간이 지난 데이터 정리 (excluded 14일 삭제, rss_desc 30일 NULL, batch_run 90일 삭제)")
    p_ret.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 대상 건수만 출력")

    args = parser.parse_args(argv)

    if args.command == "collect":
        from klb.run import run_collect
        return run_collect(dry_run=args.dry_run, feed_id=args.feed_id)
    if args.command == "match":
        from klb.match_job import run_match
        return run_match(dry_run=args.dry_run, limit=args.limit, recheck_days=args.recheck_excluded)
    if args.command == "retention":
        from klb.retention import run_retention
        return run_retention(dry_run=args.dry_run)
    return 2


if __name__ == "__main__":
    sys.exit(main())
