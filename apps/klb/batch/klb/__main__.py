"""명령줄 진입점: python -m klb <명령>

  python -m klb collect [--dry-run] [--feed-id N]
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

    args = parser.parse_args(argv)

    if args.command == "collect":
        from klb.run import run_collect
        return run_collect(dry_run=args.dry_run, feed_id=args.feed_id)
    return 2


if __name__ == "__main__":
    sys.exit(main())
