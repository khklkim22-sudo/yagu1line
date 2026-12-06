"""명령줄 진입점: python -m processor <명령>  (apps/yagu/batch에서 실행)

  python -m processor tag-report [--days N] [--samples N]
      쌓인 기사 제목에 구단 태깅을 적용해 결과만 보여 준다 (DB는 SELECT만, 읽기 전용 연결).
  python -m processor sim-report [--days N] [--samples N]
      제목 유사도(TF-IDF) 점수 분포와 구간별 표본 쌍, 묶기 결과(바로 묶기 / AI 판정 / 새 사건) 추정 (DB 읽기만).
  python -m processor llm-check [--send]
      Claude 연결 확인: 실제 제목 2쌍을 "같은 소식인가" 판정 요청 1번. --send가 없으면 보낼 내용만 출력 (API 호출 없음).
  python -m processor cluster [--dry-run] [--ai] [--limit N] [--samples N]
      묶이지 않은 기사(status new)를 사건(story)으로 묶는다. --dry-run은 DB 읽기만 하고 결과를 출력한다.
      dry-run에서 --ai를 주면 애매한 기사는 Claude에 실제로 묻는다 (소액 과금). 실제 실행은 항상 Claude 판정을 쓴다.
      10건마다 진행(경과 시간, Claude 호출 수·시간, 저장 시간, 재연결, 보류)을 출력한다.
      저장 중 DB 연결이 끊기면 새로 연결해 한 번 다시 저장하고, 실패로 끝나면 batch_run을 failed로 닫는다 (5회차).
  python -m processor cluster-report [--min N] [--limit N] [--story ID ...]
      묶인 사건과 소속 기사 제목 (검수용, DB 읽기만).
  python -m processor cluster --dry-run [--ai] --replay 2026-12-01 2026-12-03
      그 기간(KST) 기사를 상태와 상관없이 기존 사건 없이 처음부터 다시 묶어 본다 (규칙 비교용, DB 읽기만, 6회차).
  python -m processor summarize [--dry-run] [--limit N] [--story ID ...] [--input title|desc|both]
      사건 한 줄 요약 (10회차 시험, 11회차 저장). 대상은 아직 요약 안 한 사건과 기사가 크게 는 사건
      (config/summary_rules.yaml resummary_*), 최근 사건부터. 실제 실행은 story.summary_line 등에 저장하고 batch_run('summarize')을 남긴다.
      --dry-run은 DB 읽기만 (기본 20개). --story는 기준과 상관없이 그 사건만. desc·both(제목+설명 비교)는 --dry-run 전용.
  cluster는 묶기 뒤 사건 합치기(같은 소식으로 쪼개진 사건 합치기, 7회차)까지 한다.
  실제 실행은 합친 결과를 저장한다: 흡수된 사건은 status 'merged' + merged_into (8회차, migrations/010).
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


# llm-check 비용 표시용 참고 가격 (Claude Haiku 5.5, 프롬프트 10만 토큰 이하, 2026-11 기준, 1M 토큰당 달러)
_HAIKU_PRICE_IN, _HAIKU_PRICE_OUT = 0.10, 0.50

_CHECK_SYSTEM = (
    "너는 KBO 야구 뉴스 편집자다. 기사 제목 두 개가 같은 소식(같은 사건·계약·발표·경기)을 다루는지 판정한다. "
    "같은 선수가 나와도 다른 소식이면 false다. 제목에 있는 사실만 보고, 이유는 한국어 한 문장으로 쓴다."
)
_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "pairs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "same": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "same", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["pairs"],
    "additionalProperties": False,
}


def llm_check(send: bool) -> int:
    from processor.similarity import TfidfModel, cosine, load_cluster_rules

    rules = load_cluster_rules()
    rows = _fetch_articles(rules.idf_days)
    if rows is None:
        return 1
    model = TfidfModel(r[1] for r in rows)
    vecs = [model.vector(r[1]) for r in rows]
    window = timedelta(hours=rules.window_hours)

    # AI 판정 구간(ai_threshold ~ assign_threshold)에서 가장 높은 쌍과 가장 낮은 쌍을 고른다
    mid = []
    for i in range(len(rows)):
        for j in range(i):
            if rows[i][2] - rows[j][2] <= window:
                s = cosine(vecs[i], vecs[j])
                if rules.ai_threshold <= s < rules.assign_threshold:
                    mid.append((s, j, i))
    if len(mid) < 2:
        print("AI 판정 구간의 제목 쌍이 2개보다 적습니다.")
        return 1
    mid.sort()
    picked = [mid[-1], mid[0]]
    lines = []
    for n, (s, j, i) in enumerate(picked, 1):
        lines.append(f"{n}. A: {rows[j][1]}\n   B: {rows[i][1]}")
    user = "아래 제목 쌍마다 같은 소식인지 판정해 줘.\n\n" + "\n".join(lines)

    print(f"모델 {rules.llm_model}, effort {rules.llm_effort}, max_tokens {rules.llm_max_tokens}")
    for n, (s, _, _) in enumerate(picked, 1):
        print(f"  쌍 {n}: TF-IDF {s:.3f}")
    print("\n[system]\n" + _CHECK_SYSTEM + "\n\n[user]\n" + user)
    if not send:
        print("\n보낼 내용만 출력했습니다 (API 호출 없음). 실제로 보내려면 --send")
        return 0

    from newscore.llm import LlmError, ask_json, make_client

    try:
        result = ask_json(make_client(), model=rules.llm_model, system=_CHECK_SYSTEM, user=user,
                          schema=_CHECK_SCHEMA, max_tokens=rules.llm_max_tokens, effort=rules.llm_effort)
    except LlmError as e:
        print(f"\n응답을 쓸 수 없음: {e}")
        return 1
    except Exception as e:   # 인증·네트워크 등 SDK 오류
        print(f"\n호출 실패: {type(e).__name__}: {e}")
        return 1

    print("\n■ 응답")
    for p in result.data.get("pairs", []):
        print(f"  쌍 {p.get('id')}: {'같은 소식' if p.get('same') else '다른 소식'} — {p.get('reason')}")
    cost = result.tokens_in * _HAIKU_PRICE_IN / 1e6 + result.tokens_out * _HAIKU_PRICE_OUT / 1e6
    print(f"\n토큰: 입력 {result.tokens_in} / 출력 {result.tokens_out} (생각 포함), "
          f"참고 비용 약 ${cost:.5f}, 응답 모델 {result.model}, request_id {result.request_id}")
    print("DB 변경 없음.")
    return 0


_ACTION_KO = {"assign": "바로 묶기", "ai_assign": "AI → 기존 사건", "ai_new": "AI → 새 사건",
              "ai_bad": "AI 답 범위 밖 → 새 사건",
              "new": "새 사건", "ai_needed": "AI 판정 필요(임시 새 사건)", "pending": "보류(판정 실패)"}

PROGRESS_EVERY = 10          # cluster 진행 출력 간격 (기사 수)


class TimedJudge:
    """판정기를 감싸 호출 수·걸린 시간을 잰다 (5회차: 기사당 39초 원인 확인용). 실패한 호출도 센다."""

    def __init__(self, judge, clock=None):
        import time

        self.judge = judge
        self.clock = clock or time.monotonic
        self.calls = 0
        self.seconds = 0.0
        self.max_seconds = 0.0

    def __call__(self, *args):
        start = self.clock()
        try:
            return self.judge(*args)
        finally:
            took = self.clock() - start
            self.calls += 1
            self.seconds += took
            self.max_seconds = max(self.max_seconds, took)

    @property
    def avg_seconds(self) -> float:
        return self.seconds / self.calls if self.calls else 0.0


class Saver:
    """묶기 저장. 저장 중 DB 연결이 끊기면(OperationalError) 새로 연결해 그 기사를 한 번 다시 저장한다.

    12/5 첫 실행(batch_run 407)이 3시간 만에 'server closed the connection unexpectedly'로 멈춘 뒤 추가.
    다시 저장할 때 이미 커밋돼 있었으면 save_decision이 '이미 묶임'(False)으로 건너뛴다.
    """

    def __init__(self, connect, conn, save, clock=None):
        import time

        self.connect = connect       # 인자 없이 새 연결을 돌려주는 함수
        self.conn = conn
        self._save = save            # (conn, *args) → bool  (store.save_decision에 schema 등을 묶은 것)
        self.clock = clock or time.monotonic
        self.reconnects = 0
        self.seconds = 0.0

    def save(self, *args) -> bool:
        return self.run(self._save, *args)

    def run(self, fn, *args):
        """fn(conn, *args)를 실행한다. 연결이 끊기면 새로 연결해 한 번 다시 (합치기 저장도 이것을 쓴다, 8회차)."""
        import psycopg

        start = self.clock()
        try:
            try:
                return fn(self.conn, *args)
            except psycopg.OperationalError:
                self.reconnect()
                return fn(self.conn, *args)
        finally:
            self.seconds += self.clock() - start

    def reconnect(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
        self.conn = self.connect()
        self.reconnects += 1


def _finish_failed(saver: Saver, schema: str, run_id: int, saved: int, error: Exception,
                   tokens_in: int, tokens_out: int) -> None:
    """batch_run을 failed로 닫는다. 연결이 죽어 있으면 새 연결로 한 번 더 (407처럼 running으로 남지 않게)."""
    import psycopg

    from newscore import batchlog

    def write(conn):
        conn.rollback()
        batchlog.finish_batch_run(conn, schema, run_id, "failed", item_count=saved,
                                  error_msg=f"{type(error).__name__}: {error}"[:1000],
                                  tokens_in=tokens_in, tokens_out=tokens_out)
        conn.commit()

    try:
        write(saver.conn)
    except psycopg.OperationalError:
        try:
            saver.reconnect()
            write(saver.conn)
        except Exception as e2:
            print(f"batch_run {run_id}을 failed로 기록하지 못했습니다 ({type(e2).__name__}: {e2}). "
                  "SQL Editor에서 직접 닫아 주세요.")


def judge_failure_summary(decisions, merge_failed: list[str]) -> str | None:
    """Claude 판정 실패(보류·합치기 실패)가 있으면 batch_run.error_msg에 적을 요약, 없으면 None.

    9회차: Actions에서 키 문제로 판정이 전부 실패했는데 batch_run이 success(저장 0, 토큰 0)로 남아
    원인을 로그에서만 볼 수 있었다. 실패가 있으면 failed로 닫고 건수와 첫 오류를 남긴다.
    """
    pending = [d for d in decisions if d.action == "pending"]
    if not pending and not merge_failed:
        return None
    parts = []
    if pending:
        parts.append(f"판정 보류 {len(pending)}건 (첫 오류 article {pending[0].article_id}: {pending[0].note})")
    if merge_failed:
        parts.append(f"합치기 판정 실패 {len(merge_failed)}건 (첫 오류 {merge_failed[0]})")
    return "; ".join(parts)[:1000]


def cluster_command(dry_run: bool, use_ai: bool, limit: int | None, samples: int,
                    replay: tuple[str, str] | None = None) -> int:
    """replay=(시작일, 종료일) KST: 그 기간 기사를 상태와 상관없이 기존 사건 없이 처음부터 다시 묶어 본다 (dry-run 전용)."""
    from datetime import datetime as _dt

    from newscore import batchlog
    from newscore import store as ns_store

    from collector.settings import get_settings
    from processor import store
    from processor.cluster import (OVERSEAS, Clusterer, Merger, apply_merges, make_llm_judge,
                                   make_llm_merge_judge)
    from processor.similarity import TfidfModel, load_cluster_rules

    rules = load_cluster_rules()
    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. 저장소 최상위 .env를 확인하세요.")
        return 1
    schema = settings.db_schema
    use_ai = use_ai or not dry_run

    def connect():
        c = ns_store.connect(settings.database_url, application_name="yagu-cluster")
        if dry_run:
            c.read_only = True
        return c

    if use_ai:
        # SDK가 요청 한도(429)·서버 오류로 자동 재시도하면 "Retrying request ..." 줄이 보이게 한다 (느린 원인 확인용)
        import logging
        logging.basicConfig(format="  [%(name)s] %(message)s")
        logging.getLogger("anthropic").setLevel(logging.INFO)

    with connect() as conn:
        team_ids = store.load_team_ids(conn, schema)
        if not dry_run and OVERSEAS not in team_ids:
            print("team에 OVERSEAS(해외야구) 행이 없습니다. db/yagu/migrations/009를 먼저 적용하세요.")
            return 1
        if not dry_run and not store.has_merged_column(conn, schema):
            print("story.merged_into가 없습니다. db/yagu/migrations/010을 먼저 적용하세요 (사건 합치기 저장에 필요).")
            return 1
        if replay:
            start, end = (_dt.strptime(d, "%Y-%m-%d").replace(tzinfo=KST) for d in replay)
            articles = store.load_articles_between(conn, schema, start, end + timedelta(days=1), limit)
        else:
            articles = store.load_new_articles(conn, schema, limit)
        if not articles:
            print("묶을 기사가 없습니다." if replay else "묶을 기사(status new)가 없습니다.")
            return 0
        window = timedelta(hours=rules.window_hours)
        stories = [] if replay else store.load_window_stories(conn, schema, articles[0][2] - window)
        idf_rows = dict(store.load_idf_titles(conn, schema, rules.idf_days))
        idf_rows.update({a[0]: a[1] for a in articles})
        model = TfidfModel(idf_rows.values())
        for s in stories:
            s.vectors = [model.vector(t) for t in s.titles]

        judge = merge_judge = None
        if use_ai:
            from newscore.llm import make_client
            client = make_client()
            judge = TimedJudge(make_llm_judge(client, rules))
            merge_judge = TimedJudge(make_llm_merge_judge(client, rules))
        clusterer = Clusterer(rules, model, stories, judge=judge)

        saver = Saver(connect, conn, lambda c, *a: store.save_decision(c, schema, *a))
        run_id = None
        if not dry_run:
            run_id = batchlog.start_batch_run(conn, schema, "cluster")
            conn.commit()
        decisions, saved, skipped = [], 0, 0
        merger = None
        key_to_id: dict[int, int] = {}
        by_key = {s.key: s for s in stories}
        import time
        started = time.monotonic()

        def progress(done: int) -> None:
            pending = sum(1 for d in decisions if d.action == "pending")
            line = f"  … {done}/{len(articles)}건, {time.monotonic() - started:.0f}초"
            if judge is not None:
                line += (f", Claude {judge.calls}회 합 {judge.seconds:.0f}초"
                         f"(평균 {judge.avg_seconds:.1f}·최대 {judge.max_seconds:.1f})")
            if not dry_run:
                line += f", 저장 합 {saver.seconds:.0f}초, 재연결 {saver.reconnects}회"
            print(line + f", 보류 {pending}", flush=True)

        try:
            for done, (article_id, title, published_at) in enumerate(articles, 1):
                d = clusterer.process(article_id, title, published_at)
                decisions.append(d)
                if d.story_key is not None and d.story_key not in by_key:
                    by_key[d.story_key] = next(s for s in clusterer.stories if s.key == d.story_key)
                if not dry_run and d.clustered:
                    if saver.save(d, by_key[d.story_key], published_at, team_ids, key_to_id):
                        saved += 1
                    else:
                        skipped += 1
                if done % PROGRESS_EVERY == 0 or done == len(articles):
                    progress(done)

            # --- 사건 합치기 (7회차 판정, 8회차 DB 반영: migrations/010) ---
            merger = Merger(rules, judge=merge_judge)
            merge_started = time.monotonic()

            def merge_progress(done: int, total: int) -> None:
                if done % (PROGRESS_EVERY * 2) == 0 or done == total:
                    line = f"  … 합치기 {done}/{total}개 사건, {time.monotonic() - merge_started:.0f}초"
                    if merge_judge is not None:
                        line += (f", Claude {merge_judge.calls}회 "
                                 f"(평균 {merge_judge.avg_seconds:.1f}·최대 {merge_judge.max_seconds:.1f})")
                    print(line + f", 실패 {len(merger.failed)}", flush=True)

            touched_keys = {s.key for s in clusterer.stories if s.article_ids}
            merge_groups = merger.plan(clusterer.stories, touched_keys, merge_progress)
            before = {s.key: (s.headline, len(s.titles)) for s in clusterer.stories}
            merge_saved, merge_skipped = 0, []
            if not dry_run:
                for g in merge_groups:
                    result = saver.run(lambda c, g=g: store.save_merge(c, schema, g, key_to_id))
                    if result is None:
                        merge_saved += 1
                    else:
                        merge_skipped.append(f"{before[g.target_key][0][:40]} … : {result}")
            final_stories = apply_merges(clusterer.stories, merge_groups)
        except Exception as e:
            if run_id is not None:
                _finish_failed(saver, schema, run_id, saved, e,
                               clusterer.tokens_in + (merger.tokens_in if merger else 0),
                               clusterer.tokens_out + (merger.tokens_out if merger else 0))
            raise
        # 판정 실패가 있으면 저장한 결과는 그대로 두고 batch_run만 failed로 닫는다 (보류 기사는 다음 실행에서 다시 판정)
        failure = judge_failure_summary(decisions, merger.failed)
        if run_id is not None:
            batchlog.finish_batch_run(saver.conn, schema, run_id, "failed" if failure else "success",
                                      item_count=saved, error_msg=failure,
                                      tokens_in=clusterer.tokens_in + merger.tokens_in,
                                      tokens_out=clusterer.tokens_out + merger.tokens_out)
            saver.conn.commit()
        if saver.conn is not conn:
            saver.conn.close()

    # --- 결과 출력 ---
    counts = Counter(d.action for d in decisions)
    span = f"{articles[0][2].astimezone(KST):%m-%d %H:%M} ~ {articles[-1][2].astimezone(KST):%m-%d %H:%M} KST"
    print(f"{'[dry-run] ' if dry_run else ''}{'[다시 묶기 시험] ' if replay else ''}"
          f"기사 {len(articles)}건 ({span}), 기존 사건 {len(stories)}개, "
          f"Claude 판정 {'사용' if use_ai else '안 함'}")
    for action in _ACTION_KO:
        if counts[action]:
            print(f"  {_ACTION_KO[action]:<22} {counts[action]:>5}건  {counts[action] / len(decisions):6.1%}")
    if use_ai:
        print(f"  토큰: 입력 {clusterer.tokens_in} / 출력 {clusterer.tokens_out}")
    touched = [s for s in final_stories if s.article_ids]
    new_stories = [s for s in touched if s.is_new]
    multi = sorted((s for s in touched if len(s.titles) > 1), key=lambda s: (-len(s.titles), s.first_at))
    print(f"  사건: 새로 {len(new_stories)}개, 기사 2건 이상 {len(multi)}개, "
          f"해외야구 태그 {sum(1 for s in touched if OVERSEAS in s.teams)}개")
    if not dry_run:
        print(f"  DB 저장: 기사 {saved}건 묶음, 이미 묶여 건너뜀 {skipped}건")
    for d in decisions:
        if d.action == "pending":
            print(f"  보류 article {d.article_id}: {d.note}")
    if merger is not None:
        n_absorbed = sum(len(g.absorbed_keys) for g in merge_groups)
        print(f"  사건 합치기: 후보가 있던 사건 {merger.asked}개, "
              + (f"Claude {merge_judge.calls}회(토큰 입력 {merger.tokens_in} / 출력 {merger.tokens_out}), "
                 if merge_judge is not None else "Claude 판정 안 함(--ai 없음), ")
              + f"합친 묶음 {len(merge_groups)}개 → 사건 {n_absorbed}개 줄어 {len(touched)}개")
        for f in merger.failed:
            print(f"  합치기 실패 {f}")
        if not dry_run:
            print(f"  합치기 DB 저장: {merge_saved}묶음, 건너뜀 {len(merge_skipped)}묶음")
            for s in merge_skipped:
                print(f"  합치기 건너뜀 {s}")
    if merge_groups:
        print(f"\n■ 합친 사건 ({len(merge_groups)}묶음, 남는 사건 ← 흡수된 사건)")
        for g in merge_groups:
            h, n = before[g.target_key]
            total = n + sum(before[k][1] for k in g.absorbed_keys)
            print(f"  [합계 {total}건] {h} ({n}건)")
            for k in g.absorbed_keys:
                print(f"      ← {before[k][0]} ({before[k][1]}건)")
        print("\n■ 합치기 판정 (고른 것만, 기준 사건 → 고른 후보 / Claude 이유)")
        for j in merger.judgments:
            if j.picked_keys:
                print(f"  {before[j.base_key][0]}  [후보 {len(j.candidate_keys)}개]")
                for k in j.picked_keys:
                    print(f"      → {before[k][0]}")
                print(f"      이유: {j.reason}")
    if samples:
        print(f"\n■ 기사가 많은 사건 (상위 {samples}개{', 합친 뒤' if merge_groups else ''})")
        for s in multi[:samples]:
            teams = ",".join(sorted(s.teams)) or "-"
            print(f"  [{len(s.titles)}건 · {teams}] {s.headline}")
            shown = s.titles[1:] if replay else s.titles[1:5]     # 다시 묶기 시험은 검수용이라 전부
            for t in shown:
                print(f"      · {t}")
            if len(s.titles) - 1 > len(shown):
                print(f"      · … 외 {len(s.titles) - 1 - len(shown)}건")
        for d in (d for d in decisions if d.action == "ai_bad"):
            print(f"  AI 답 범위 밖 → 새 사건: article {d.article_id} ({d.note})")
        ai = [d for d in decisions if d.action in ("ai_assign", "ai_new")]
        if ai:
            titles = {a[0]: a[1] for a in articles}
            heads = {s.key: s.headline for s in clusterer.stories}
            print(f"\n■ Claude 판정 표본 (최대 {samples}건)")
            for d in ai[:samples]:
                where = f"→ {heads.get(d.story_key)}" if d.action == "ai_assign" else "→ 새 사건"
                print(f"  ({d.score:.2f}) {titles[d.article_id]}\n        {where}")
    if dry_run:
        print("\nDB 변경 없음 (dry-run).")
    if failure:
        # 종료 코드 1 → Actions의 '묶기 실행' 단계가 빨간색으로 보인다 (수집 결과에는 영향 없음)
        print(f"\nClaude 판정 실패가 있어 실패로 끝냅니다: {failure}")
        return 1
    return 0


def summarize_command(dry_run: bool, limit: int | None, story_ids: list[int] | None, input_mode: str) -> int:
    """사건 한 줄 요약 (10회차 시험, 11회차 저장).

    대상: --story가 있으면 그 사건(draft·published), 없으면 아직 요약 안 했거나 기사가 크게 는 사건 (store.pick_summary_targets).
    실제 실행: 사건마다 요약을 저장한다 (요약을 비운 사건도 summarized_at·summary_article_count 기록).
    호출 오류(키·네트워크)가 난 사건은 저장하지 않아 다음 실행에서 다시 시도하고, batch_run은 failed + 종료 코드 1.
    --dry-run: DB 읽기만 (Claude는 호출한다, 사건마다 1~2회 × 입력 방식 수).
    """
    import time

    from newscore import batchlog
    from newscore import store as ns_store

    from collector.settings import get_settings
    from processor import store
    from processor.similarity import load_cluster_rules
    from processor.summary import load_summary_rules, make_llm_ask, summarize_story

    rules = load_summary_rules()
    llm_rules = load_cluster_rules()
    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. 저장소 최상위 .env를 확인하세요.")
        return 1
    schema = settings.db_schema
    modes = {"title": [False], "desc": [True], "both": [False, True]}[input_mode]

    def connect():
        c = ns_store.connect(settings.database_url, application_name="yagu-summary")
        if dry_run:
            c.read_only = True
        return c

    with connect() as conn:
        if not store.has_summary_count_column(conn, schema):
            print("story.summary_article_count가 없습니다. db/yagu/migrations/011을 먼저 적용하세요.")
            return 1
        ids = story_ids or store.pick_summary_targets(conn, schema, rules, limit)
        stories = store.load_summary_stories(conn, schema, ids, with_desc=True in modes) if ids else []
        if not stories:
            print("요약할 사건이 없습니다.")
            return 0

        from newscore.llm import make_client
        ask = make_llm_ask(make_client(), llm_rules)
        saver = Saver(connect, conn, lambda c, *a: store.save_summary(c, schema, *a))
        run_id = None
        if not dry_run:
            run_id = batchlog.start_batch_run(conn, schema, "summarize")
            conn.commit()
        label = {False: "제목만", True: "제목+설명"}
        totals = {m: Counter() for m in modes}
        saved, not_saved = 0, []
        first_error = None
        started = time.monotonic()
        try:
            for i, s in enumerate(stories, 1):
                print(f"\n■ 사건 {s.story_id} · 기사 {s.article_count}건 · 구단 {s.teams or '-'}")
                print(f"  대표: {s.headline}")
                for a in s.articles[1:4]:
                    print(f"      · {a.title}")
                if len(s.articles) > 4:
                    print(f"      · … 외 {len(s.articles) - 4}건")
                for use_desc in modes:
                    r = summarize_story(s, ask, rules, use_desc)
                    c = totals[use_desc]
                    c["calls"] += r.attempts
                    c["tokens_in"] += r.tokens_in
                    c["tokens_out"] += r.tokens_out
                    tag = f"  [{label[use_desc]}]"
                    if r.error:
                        c["error"] += 1
                        first_error = first_error or f"story {s.story_id}: {r.error}"
                        print(f"{tag} ✗ 호출 오류: {r.error}")
                        continue        # 저장하지 않는다 → 다음 실행에서 다시 시도
                    if r.skipped:
                        c["skipped"] += 1
                        print(f"{tag} — 요약 안 함: {r.skipped}")
                    elif r.summary is None:
                        c["rejected"] += 1
                        print(f"{tag} ✗ 검사 통과 못 함 ({r.problem}): {r.rejected}")
                    else:
                        c["ok"] += 1
                        if r.first_problem:
                            c["retried"] += 1
                        print(f"{tag} {r.summary}  ({len(r.summary)}자"
                              + (f", 다시 요청: {r.first_problem}" if r.first_problem else "") + ")")
                    if r.reason:
                        print(f"      이유: {r.reason}")
                    if not dry_run:     # 실제 실행은 제목만 한 가지 (main에서 막는다)
                        if saver.save(s.story_id, r.summary, s.article_count):
                            saved += 1
                        else:
                            not_saved.append(s.story_id)
                            print("      저장 안 함: 그 사이 사건 상태가 바뀜 (합쳐졌거나 숨김)")
                if i % 10 == 0:
                    print(f"  … {i}/{len(stories)}개 사건, {time.monotonic() - started:.0f}초", flush=True)
        except Exception as e:
            if run_id is not None:
                _finish_failed(saver, schema, run_id, saved, e,
                               sum(t["tokens_in"] for t in totals.values()),
                               sum(t["tokens_out"] for t in totals.values()))
            raise
        errors = sum(totals[m]["error"] for m in modes)
        failure = f"호출 오류 {errors}건 (첫 오류 {first_error})"[:1000] if errors else None
        if run_id is not None:
            batchlog.finish_batch_run(saver.conn, schema, run_id, "failed" if failure else "success",
                                      item_count=saved, error_msg=failure,
                                      tokens_in=totals[False]["tokens_in"], tokens_out=totals[False]["tokens_out"])
            saver.conn.commit()
        if saver.conn is not conn:
            saver.conn.close()

    print(f"\n{'[dry-run] ' if dry_run else ''}사건 {len(stories)}개, {time.monotonic() - started:.0f}초")
    for use_desc in modes:
        c = totals[use_desc]
        print(f"  [{label[use_desc]}] 통과 {c['ok']}개(다시 요청 후 통과 {c['retried']}), 검사 실패 {c['rejected']}, "
              f"사진 사건 건너뜀 {c['skipped']}, 호출 오류 {c['error']} / Claude {c['calls']}회, "
              f"토큰 입력 {c['tokens_in']} / 출력 {c['tokens_out']}")
    if dry_run:
        print("\nDB 변경 없음 (dry-run).")
    else:
        print(f"  DB 저장: 사건 {saved}개 (요약을 비운 사건 포함), 상태가 바뀌어 건너뜀 {len(not_saved)}개, "
              f"재연결 {saver.reconnects}회, batch_run {run_id}")
    if failure:
        print(f"\n호출 오류가 있어 실패로 끝냅니다 (그 사건은 다음 실행에서 다시 시도): {failure}")
        return 1
    return 0


def cluster_report(min_count: int, limit: int, story_ids: list[int] | None) -> int:
    """묶인 사건의 소속 기사 제목을 보여 준다 (5회차 검수용, DB 읽기만)."""
    from newscore import store as ns_store

    from collector.settings import get_settings
    from processor import store

    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. 저장소 최상위 .env를 확인하세요.")
        return 1
    with ns_store.connect(settings.database_url, application_name="yagu-processor-report") as conn:
        conn.read_only = True
        rows = store.load_story_articles(conn, settings.db_schema, min_count, limit, story_ids)
    if not rows:
        print("조건에 맞는 사건이 없습니다.")
        return 0
    current = None
    for sid, count, headline, teams, article_id, published_at, source, title in rows:
        if sid != current:
            current = sid
            print(f"\n■ 사건 {sid} · 기사 {count}건 · 구단 {teams or '-'}\n  대표: {headline}")
        print(f"  {published_at.astimezone(KST):%m-%d %H:%M} {source:<6} {title}  (#{article_id})")
    print(f"\n사건 {len({r[0] for r in rows})}개. DB 변경 없음 (읽기 전용).")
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
    p = sub.add_parser("llm-check", help="Claude 연결 확인 (제목 2쌍 판정 1번, --send 없으면 보낼 내용만 출력)")
    p.add_argument("--send", action="store_true", help="실제로 API를 호출한다 (소액 과금)")
    p = sub.add_parser("cluster", help="묶이지 않은 기사를 사건으로 묶는다 (--dry-run은 DB 읽기만)")
    p.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 출력")
    p.add_argument("--ai", action="store_true", help="dry-run에서도 애매한 기사를 Claude에 묻는다 (소액 과금)")
    p.add_argument("--limit", type=int, help="이번에 처리할 기사 수 (발행 순, 기본: 전부)")
    p.add_argument("--samples", type=int, default=10, help="보여 줄 사건·판정 표본 수 (기본 10, 0이면 생략)")
    p.add_argument("--replay", nargs=2, metavar=("YYYY-MM-DD", "YYYY-MM-DD"),
                   help="(--dry-run 전용) 이 기간(KST, 양끝 포함) 기사를 상태와 상관없이 처음부터 다시 묶어 본다")
    p = sub.add_parser("cluster-report", help="묶인 사건의 소속 기사 제목 (검수용, DB 읽기만)")
    p.add_argument("--min", type=int, default=5, help="기사 수가 이 이상인 사건만 (기본 5)")
    p.add_argument("--limit", type=int, default=10, help="보여 줄 사건 수, 기사 많은 순 (기본 10)")
    p.add_argument("--story", type=int, nargs="+", help="이 사건 번호만 (--min·--limit 무시)")
    p = sub.add_parser("summarize", help="사건 한 줄 요약 (아직 안 한 사건·기사가 크게 는 사건, --dry-run은 DB 읽기만, Claude 호출)")
    p.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 결과만 출력 (Claude는 호출한다)")
    p.add_argument("--limit", type=int, help="이번에 요약할 사건 수, 최근 사건부터 (기본: 실제 실행은 전부, dry-run은 20)")
    p.add_argument("--story", type=int, nargs="+", help="이 사건 번호만 (기준과 상관없이 다시 요약, --limit 무시)")
    p.add_argument("--input", choices=("title", "desc", "both"), default="title",
                   help="Claude에 넘길 입력: title=제목만, desc=제목+RSS 설명, both=둘 다 비교 (기본 title, desc·both는 --dry-run 전용)")
    args = parser.parse_args(argv)
    if args.command == "summarize":
        if args.input != "title" and not args.dry_run:
            # 저장하는 요약의 입력은 제목만 (12/6 결정: 저작권 상담 전까지, PRD 9장 rss_desc 항목은 미결정)
            parser.error("--input desc·both는 --dry-run과 함께만 쓸 수 있습니다 (저장하는 요약은 제목만)")
        limit = args.limit if args.limit is not None or not args.dry_run else 20
        return summarize_command(args.dry_run, limit, args.story, args.input)
    if args.command == "cluster-report":
        return cluster_report(args.min, args.limit, args.story)
    if args.command == "cluster":
        if args.replay and not args.dry_run:
            parser.error("--replay는 --dry-run과 함께만 쓸 수 있습니다 (DB에 쓰지 않는 시험)")
        return cluster_command(args.dry_run, args.ai, args.limit, args.samples, args.replay)
    if args.command == "llm-check":
        return llm_check(args.send)
    if args.command == "tag-report":
        return tag_report(args.days, args.samples)
    if args.command == "sim-report":
        return sim_report(args.days, args.samples)
    return 2


if __name__ == "__main__":
    sys.exit(main())
