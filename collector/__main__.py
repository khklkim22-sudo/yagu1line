"""명령줄 진입점: python -m collector <명령>

  python -m collector run [--dry-run] [--feed-id N]
  python -m collector inspect <피드URL> [--filter] [--limit N]
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    # 출력이 파일·파이프로 갈 때 한글 때문에 멈추지 않도록
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(prog="python -m collector", description="야구한줄 RSS 수집기")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="DB 없이 피드 하나를 점검")
    p_inspect.add_argument("url", help="점검할 피드 주소")
    p_inspect.add_argument("--filter", action="store_true", help="야구 필터 결과도 표시")
    p_inspect.add_argument("--limit", type=int, default=15, help="목록에 보일 항목 수 (기본 15)")

    p_run = sub.add_parser("run", help="활성 피드를 수집해 DB에 저장")
    p_run.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 출력")
    p_run.add_argument("--feed-id", type=int, help="이 피드만 수집 (수집 간격 무시)")

    args = parser.parse_args(argv)

    if args.command == "run":
        from collector.run import run_collect
        return run_collect(dry_run=args.dry_run, feed_id=args.feed_id)
    if args.command == "inspect":
        from collector.inspect_feed import run_inspect
        return run_inspect(args.url, use_filter=args.filter, limit=args.limit)
    return 2


if __name__ == "__main__":
    sys.exit(main())
