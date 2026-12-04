"""리팩터링 전후 야구한줄 수집 결과 비교 (0단계 완료 기준, DB에 쓰지 않음).

    python tools/compare_collect.py                       # 활성 피드 전체 (DB는 읽기 전용 SELECT만)
    python tools/compare_collect.py --feed-id 6           # 피드 하나
    python tools/compare_collect.py --url https://isplus.com/rss --needs-filter   # DB 없이 주소로

방법
  1. 피드를 한 번만 받아 임시 폴더에 저장한다 → 전후 코드가 같은 XML을 처리한다.
     (실시간 피드를 두 번 받으면 그 사이에 기사가 바뀌어 비교가 흔들린다)
  2. 전 코드: `git archive <ref>`로 collector/·config/를 임시 폴더에 풀어 별도 프로세스로 실행
  3. 후 코드: newscore + 야구한줄 정책(apps/yagu/batch/collector/policy.py)
  4. 피드마다 건수, url_hash 목록(순서 포함), 저장 값(url·title·rss_desc·published_at), 통계를 비교
     pubDate가 없는 기사의 대체 시각은 양쪽에 같은 고정값을 넣는다.

종료 코드: 모두 같으면 0, 하나라도 다르면 1, 실행 오류 2
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / "packages" / "newscore"), str(REPO_ROOT / "apps" / "yagu" / "batch")]

from newscore.fetch import FetchError, fetch_feed  # noqa: E402
from newscore.parse import parse_feed  # noqa: E402
from newscore.pipeline import prepare_articles  # noqa: E402
from newscore.store import FeedRow  # noqa: E402

from collector import policy  # noqa: E402
from collector.settings import get_settings  # noqa: E402

FALLBACK_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)   # 날짜 없는 기사의 대체 시각 (양쪽 동일)
FIELDS = ("url", "url_hash", "title", "rss_desc", "published_at")
STAT_FIELDS = ("fetched", "invalid_link", "excluded", "dup_in_feed", "no_date")

# 리팩터링 전 코드에서 실행할 스크립트. argv: [전 코드 폴더, 입력 JSON 경로]
BEFORE_SCRIPT = r'''
import json, sys
from datetime import datetime
sys.path.insert(0, sys.argv[1])
from collector.parser import parse_feed
from collector.run import prepare_articles

job = json.load(open(sys.argv[2], encoding="utf-8"))
fallback = datetime.fromisoformat(job["fallback_time"])
out = {}
for f in job["feeds"]:
    parsed = parse_feed(open(f["path"], "rb").read())
    articles, stats = prepare_articles(parsed, f["needs_filter"], fallback)
    out[str(f["feed_id"])] = {
        "articles": [{k: (a[k].isoformat() if k == "published_at" else a[k]) for k in job["fields"]}
                     for a in articles],
        "stats": {k: getattr(stats, k) for k in job["stat_fields"]},
    }
json.dump(out, sys.stdout, ensure_ascii=False)
'''


def load_feeds_from_db(feed_id: int | None) -> list[dict]:
    """활성 피드 목록을 읽기 전용 트랜잭션으로 가져온다 (SELECT만)."""
    import psycopg
    from psycopg import sql

    settings = get_settings()
    if not settings.database_url:
        raise SystemExit("DATABASE_URL이 없습니다. --url로 주소를 직접 주거나 .env를 확인하세요.")
    query = sql.SQL("""
        select f.feed_id, s.name, f.feed_url, f.needs_filter
          from {feed} f join {source} s on s.source_id = f.source_id
         where f.is_active and s.is_active {extra}
         order by f.feed_id
    """).format(
        feed=sql.Identifier(settings.db_schema, "feed"),
        source=sql.Identifier(settings.db_schema, "source"),
        extra=sql.SQL("and f.feed_id = %(feed_id)s") if feed_id is not None else sql.SQL(""),
    )
    with psycopg.connect(settings.database_url, prepare_threshold=None, connect_timeout=15) as conn:
        conn.read_only = True
        rows = conn.execute(query, {"feed_id": feed_id}).fetchall()
        conn.rollback()
    return [{"feed_id": r[0], "name": r[1], "url": r[2], "needs_filter": r[3]} for r in rows]


def extract_before(ref: str, dest: Path) -> None:
    """git archive로 리팩터링 전 collector/·config/를 dest에 푼다 (저장소 상태는 바꾸지 않음)."""
    subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                   cwd=REPO_ROOT, check=True, capture_output=True)
    tar_bytes = subprocess.run(["git", "archive", "--format=tar", ref, "collector", "config"],
                               cwd=REPO_ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        tar.extractall(dest, filter="data")


def run_before(before_dir: Path, feeds: list[dict], work: Path) -> dict:
    job = work / "job.json"
    job.write_text(json.dumps({
        "feeds": feeds, "fallback_time": FALLBACK_TIME.isoformat(),
        "fields": FIELDS, "stat_fields": STAT_FIELDS,
    }, ensure_ascii=False), encoding="utf-8")
    script = work / "run_before.py"
    script.write_text(BEFORE_SCRIPT, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}   # 전 코드는 DB를 쓰지 않는다
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run([sys.executable, str(script), str(before_dir), str(job)],
                          cwd=work, env=env, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"전 코드 실행 실패:\n{proc.stderr}")
    return json.loads(proc.stdout)


def run_after(feeds: list[dict]) -> dict:
    rules = policy.url_rules()
    out = {}
    for f in feeds:
        parsed = parse_feed(Path(f["path"]).read_bytes(),
                            max_desc_len=policy.MAX_DESC_LEN, default_tz=policy.KST)
        row = FeedRow(feed_id=f["feed_id"], source_id=0, source_name=f["name"], feed_url=f["url"],
                      etag=None, last_modified=None, fail_count=0,
                      attrs={"needs_filter": f["needs_filter"]})
        articles, stats = prepare_articles(parsed, row, policy.classify,
                                           url_rules=rules, fallback_time=FALLBACK_TIME)
        out[str(f["feed_id"])] = {
            "articles": [{k: (a[k].isoformat() if k == "published_at" else a[k]) for k in FIELDS}
                         for a in articles],
            "stats": {k: getattr(stats, k) for k in STAT_FIELDS},
        }
    return out


def _short(value, n: int = 40) -> str:
    """차이 메시지용으로 값을 짧게 (description을 길게 출력하지 않는다)."""
    text = repr(value)
    return text if len(text) <= n else text[:n] + f"…({len(str(value))}자)"


def compare(feed: dict, before: dict, after: dict) -> list[str]:
    """다른 점 목록 (같으면 빈 목록)."""
    diffs = []
    ba, aa = before["articles"], after["articles"]
    if len(ba) != len(aa):
        diffs.append(f"건수 {len(ba)} → {len(aa)}")
    bh, ah = [a["url_hash"] for a in ba], [a["url_hash"] for a in aa]
    if bh != ah:
        only_b, only_a = set(bh) - set(ah), set(ah) - set(bh)
        diffs.append(f"url_hash 목록 다름 (전에만 {len(only_b)}건, 후에만 {len(only_a)}건"
                     + (", 순서만 다름" if not only_b and not only_a else "") + ")")
    else:
        for b, a in zip(ba, aa):
            for k in FIELDS:
                if b[k] != a[k]:
                    diffs.append(f"{k} 다름: {b['title'][:20]!r} {_short(b[k])} → {_short(a[k])}")
    for k in STAT_FIELDS:
        if before["stats"][k] != after["stats"][k]:
            diffs.append(f"통계 {k} {before['stats'][k]} → {after['stats'][k]}")
    return diffs


def main() -> int:
    ap = argparse.ArgumentParser(description="리팩터링 전후 야구한줄 수집 결과 비교 (DB 쓰기 없음)")
    ap.add_argument("--ref", default="before-monorepo", help="전 코드 Git 기준 (기본 before-monorepo)")
    ap.add_argument("--feed-id", type=int, help="이 피드만 (DB에서 읽음)")
    ap.add_argument("--url", help="DB 없이 이 피드 주소만 비교")
    ap.add_argument("--needs-filter", action="store_true", help="--url과 함께: 야구 필터 적용 피드로 취급")
    ap.add_argument("--keep-files", action="store_true", help="받은 XML과 전 코드를 지우지 않고 남김")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    if args.url:
        feeds = [{"feed_id": 0, "name": "(주소 지정)", "url": args.url, "needs_filter": args.needs_filter}]
    else:
        feeds = load_feeds_from_db(args.feed_id)
    if not feeds:
        print("비교할 활성 피드가 없습니다.")
        return 2

    work = Path(tempfile.mkdtemp(prefix="compare_collect_"))
    try:
        settings = get_settings()
        ok_feeds = []
        for f in feeds:
            try:
                res = fetch_feed(f["url"], user_agent=settings.user_agent, timeout=settings.timeout)
            except FetchError as e:
                print(f"[{f['feed_id']}] {f['name']}: 받기 실패 → 비교 제외 ({e})")
                continue
            f["path"] = str(work / f"feed_{f['feed_id']}.xml")
            Path(f["path"]).write_bytes(res.content or b"")
            ok_feeds.append(f)
        if not ok_feeds:
            return 2

        before_dir = work / "before"
        extract_before(args.ref, before_dir)
        before = run_before(before_dir, ok_feeds, work)
        after = run_after(ok_feeds)

        print(f"비교 기준: 전 = {args.ref} / 후 = 현재 작업 트리 · 피드 {len(ok_feeds)}개\n")
        all_same = True
        for f in ok_feeds:
            key = str(f["feed_id"])
            diffs = compare(f, before[key], after[key])
            b = before[key]
            line = (f"[{f['feed_id']}] {f['name']}: 저장 대상 {len(b['articles'])}건"
                    f" · 필터 제외 {b['stats']['excluded']} · 피드 내 중복 {b['stats']['dup_in_feed']}")
            if diffs:
                all_same = False
                print(f"✘ {line}")
                for d in diffs[:10]:
                    print(f"    - {d}")
            else:
                print(f"✔ {line} → 건수·url_hash·저장 값 동일")
        print("\n결과: " + ("모두 같음 ✔" if all_same else "차이 있음 ✘"))
        if args.keep_files:
            print(f"파일 보관: {work}")
        return 0 if all_same else 1
    finally:
        if not args.keep_files:
            import shutil
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
