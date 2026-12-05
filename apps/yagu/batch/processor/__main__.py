"""명령줄 진입점: python -m processor <명령>  (apps/yagu/batch에서 실행)

  python -m processor tag-report [--days N] [--samples N]
      쌓인 기사 제목에 구단 태깅을 적용해 결과만 보여 준다 (DB는 SELECT만, 읽기 전용 연결).
  python -m processor sim-report [--days N] [--samples N]
      제목 유사도(TF-IDF) 점수 분포와 구간별 표본 쌍, 묶기 결과(바로 묶기 / AI 판정 / 새 사건) 추정 (DB 읽기만).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from datetime import timedelta, timezone

KST = timezone(timedelta(hours=9))


def _fetch_articles(days: int | None):
    """(article_id, title, published_at, 매체) 목록, 발행 순. 읽기 전용 연결. DB 설정이 없으면 None."""
    from newscore import store
    from psycopg import sql

    from collector.settings import get_settings

    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. 저장소 최상위 .env를 확인하세요.")
        return None
    with store.connect(settings.database_url, application_name="yagu-processor-report") as conn:
        conn.read_only = True
        return conn.execute(
            sql.SQL("""
                select a.article_id, a.title, a.published_at, s.name
                  from {article} a join {source} s using (source_id)
                 where %(days)s::int is null or a.published_at >= now() - make_interval(days => %(days)s::int)
                 order by a.published_at, a.article_id
            """).format(article=sql.Identifier(settings.db_schema, "article"),
                        source=sql.Identifier(settings.db_schema, "source")),
            {"days": days},
        ).fetchall()


def sim_report(days: int | None, samples: int) -> int:
    from processor.similarity import TfidfModel, cosine, load_cluster_rules

    rules = load_cluster_rules()
    days = days or rules.idf_days
    rows = _fetch_articles(days)
    if rows is None:
        return 1
    if len(rows) < 2:
        print("비교할 기사가 2건보다 적습니다.")
        return 0

    model = TfidfModel(r[1] for r in rows)
    vecs = [model.vector(r[1]) for r in rows]
    window = timedelta(hours=rules.window_hours)

    # 점수 구간 (높은 쪽부터). 아래 경계 이상 ~ 위 구간 경계 미만
    edges = [(rules.assign_threshold, "바로 묶기"), (0.30, "AI 판정"), (0.20, "AI 판정"),
             (rules.ai_threshold, "AI 판정"), (0.0, "새 사건")]
    edges = [e for e in edges if e[0] <= rules.assign_threshold]
    counts: Counter = Counter()
    pairs: dict[float, list] = defaultdict(list)
    best: list[float] = [0.0] * len(rows)          # 앞서 나온 기사(시간창 안)와의 최고 점수
    n_pairs = 0
    start = 0
    for i in range(len(rows)):
        while rows[i][2] - rows[start][2] > window:
            start += 1
        for j in range(start, i):
            s = cosine(vecs[i], vecs[j])
            n_pairs += 1
            low = next(e for e, _ in edges if s >= e)
            counts[low] += 1
            if low > 0:
                pairs[low].append((s, j, i))
            best[i] = max(best[i], s)

    print(f"기사 {len(rows)}건 (최근 {days}일, IDF도 이 기사들로 계산), "
          f"시간창 {rules.window_hours:g}시간 안의 제목 쌍 {n_pairs:,}개")
    print(f"규칙: 바로 묶기 >= {rules.assign_threshold}, AI 판정 >= {rules.ai_threshold} (config/cluster_rules.yaml)")

    print("\n■ 쌍 점수 분포")
    upper = 1.0
    for low, label in edges:
        print(f"  {low:4.2f} ~ {upper:4.2f}  {counts[low]:>8,}쌍  {100 * counts[low] / max(n_pairs, 1):6.2f}%  ({label})")
        upper = low

    # 기사별 추정: 앞선 기사와의 최고 점수로 바로 묶기 / AI 판정 / 새 사건 (실제는 사건 단위라 근사값)
    kinds = ["바로 묶기" if b >= rules.assign_threshold else "AI 판정" if b >= rules.ai_threshold else "새 사건"
             for b in best]
    per_day: dict = defaultdict(Counter)
    for r, k in zip(rows, kinds):
        per_day[r[2].astimezone(KST).date()][k] += 1
    print("\n■ 기사별 추정 (앞서 나온 시간창 안 기사와의 최고 점수 기준, 사건 단위 묶기의 근사값)")
    total = Counter(kinds)
    for k in ("바로 묶기", "AI 판정", "새 사건"):
        print(f"  {k:<6} {total[k]:>5}건  {100 * total[k] / len(rows):5.1f}%")
    print("  일별 (KST)        바로 묶기  AI 판정  새 사건")
    for d in sorted(per_day):
        c = per_day[d]
        print(f"  {d}      {c['바로 묶기']:>6}  {c['AI 판정']:>7}  {c['새 사건']:>7}")
    n_days = max(len(per_day), 1)
    print(f"  → AI 판정 하루 평균 약 {total['AI 판정'] / n_days:.0f}회 (비용 추정은 3회차 llm.py에서)")

    if samples:
        for low, label in edges:
            if low <= 0:
                continue
            lst = sorted(pairs[low], reverse=True)
            if not lst:
                continue
            step = max(len(lst) // samples, 1)
            print(f"\n■ {low:.2f} 이상 구간 표본 ({label}, {len(lst):,}쌍 중 {min(samples, len(lst))}개, 점수순 고르게)")
            for s, j, i in lst[::step][:samples]:
                print(f"  {s:.3f}  [{rows[j][3]}] {rows[j][1][:48]}")
                print(f"         [{rows[i][3]}] {rows[i][1][:48]}")
    print("\nDB 변경 없음 (조회만).")
    return 0


def tag_report(days: int | None, samples: int) -> int:
    from processor.tagging import load_rules, tag_title

    rows = _fetch_articles(days)
    if rows is None:
        return 1
    rules = load_rules()
    # 최신 기사부터 보여 준다
    results = [(aid, title, src, tag_title(title, rules)) for aid, title, _pub, src in reversed(rows)]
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
    p = sub.add_parser("sim-report", help="제목 유사도 점수 분포·표본 쌍·묶기 결과 추정 (DB 읽기만)")
    p.add_argument("--days", type=int, help="최근 N일 발행 기사 (기본: cluster_rules.yaml의 idf_days)")
    p.add_argument("--samples", type=int, default=6, help="점수 구간마다 보여 줄 쌍 수 (기본 6, 0이면 생략)")
    args = parser.parse_args(argv)
    if args.command == "tag-report":
        return tag_report(args.days, args.samples)
    if args.command == "sim-report":
        return sim_report(args.days, args.samples)
    return 2


if __name__ == "__main__":
    sys.exit(main())
