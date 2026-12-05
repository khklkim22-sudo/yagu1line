"""명령줄 진입점: python -m processor <명령>  (apps/yagu/batch에서 실행)

  python -m processor tag-report [--days N] [--samples N]
      쌓인 기사 제목에 구단 태깅을 적용해 결과만 보여 준다 (DB는 SELECT만, 읽기 전용 연결).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter


def tag_report(days: int | None, samples: int) -> int:
    from newscore import store
    from psycopg import sql

    from collector.settings import get_settings
    from processor.tagging import load_rules, tag_title

    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. 저장소 최상위 .env를 확인하세요.")
        return 1
    rules = load_rules()
    with store.connect(settings.database_url, application_name="yagu-tag-report") as conn:
        conn.read_only = True
        rows = conn.execute(
            sql.SQL("""
                select a.article_id, a.title, s.name
                  from {article} a join {source} s using (source_id)
                 where %(days)s::int is null or a.published_at >= now() - make_interval(days => %(days)s::int)
                 order by a.published_at desc
            """).format(article=sql.Identifier(settings.db_schema, "article"),
                        source=sql.Identifier(settings.db_schema, "source")),
            {"days": days},
        ).fetchall()

    results = [(aid, title, src, tag_title(title, rules)) for aid, title, src in rows]
    n = len(results)
    if not n:
        print("기사가 없습니다.")
        return 0

    scope = Counter(r.scope for *_, r in results)
    per_team = Counter(code for *_, r in results for code in r.teams)
    multi = sum(1 for *_, r in results if len(r.teams) >= 2)
    by_source = Counter((src, r.scope) for _, _, src, r in results)

    print(f"기사 {n}건" + (f" (최근 {days}일)" if days else " (전체)"))
    print("\n■ 범위")
    for s in ("kbo", "overseas", "unknown"):
        print(f"  {s:<9} {scope[s]:>5}건  {100 * scope[s] / n:5.1f}%")
    print(f"  (구단 2개 이상 기사 {multi}건)")
    print("\n■ 구단별 기사 수 (여러 구단이면 각각 셈)")
    for code, _ in rules.teams:
        print(f"  {code:<8} {per_team[code]:>5}건")
    print("\n■ 매체별 범위")
    for src in sorted({src for _, _, src, _ in results}):
        cells = "  ".join(f"{s} {by_source[(src, s)]:>3}" for s in ("kbo", "overseas", "unknown"))
        print(f"  {src:<8} {cells}")

    for s, label in (("overseas", "해외야구로 본 기사"), ("unknown", "범위를 모르는 기사"),):
        picked = [x for x in results if x[3].scope == s][:samples]
        print(f"\n■ {label} (최신 {len(picked)}건)")
        for aid, title, src, r in picked:
            print(f"  {aid:>6} [{src}] {title[:70]}  ← {r.reason or '-'}")
    picked = [x for x in results if len(x[3].teams) >= 2][:samples]
    print(f"\n■ 구단 2개 이상 (최신 {len(picked)}건, 오탐 확인용)")
    for aid, title, src, r in picked:
        print(f"  {aid:>6} [{src}] {title[:70]}  ← {r.reason}")
    print("\nDB 변경 없음 (조회만).")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m processor", description="야구한줄 2단계 처리")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("tag-report", help="쌓인 기사에 구단 태깅을 적용해 결과만 출력 (DB 읽기만)")
    p.add_argument("--days", type=int, help="최근 N일 발행 기사만 (기본: 전체)")
    p.add_argument("--samples", type=int, default=15, help="유형별로 보여 줄 기사 수 (기본 15)")
    args = parser.parse_args(argv)
    if args.command == "tag-report":
        return tag_report(args.days, args.samples)
    return 2


if __name__ == "__main__":
    sys.exit(main())
