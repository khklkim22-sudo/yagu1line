"""코리안리거 1단계 리포트를 터미널에서 실행한다 (조회만, DB를 바꾸지 않음).

tools/klb_stage1_report.sql 의 블록(①~⑧)을 그대로 읽어 실행한다.
SQL을 고치면 이 스크립트도 바뀐 내용으로 실행된다.
연결은 읽기 전용(read only)으로 열어, 실수로 쓰기 문장이 섞여도 실행되지 않게 한다.
접속 문자열은 최상위 .env 의 KLB_DATABASE_URL 을 쓴다.

사용 (저장소 최상위, 가상환경 켠 상태):
    python tools/klb_stage1_report.py          # ①~⑤ (매일 보는 요약)
    python tools/klb_stage1_report.py 1 4      # 고른 블록만 (번호 1~8)
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
SQL_FILE = REPO_ROOT / "tools" / "klb_stage1_report.sql"
MARKS = "①②③④⑤⑥⑦⑧"
DEFAULT_BLOCKS = [1, 2, 3, 4, 5]


def load_blocks() -> dict[int, str]:
    """SQL 파일을 '-- ① 제목 -----' 줄 기준으로 나눠 {번호: SQL} 로 돌려준다."""
    text = SQL_FILE.read_text(encoding="utf-8")
    # 맨 위 설명 주석에도 ①~⑧이 나오므로, 끝에 '-----'가 붙은 제목 줄만 구분자로 쓴다.
    parts = re.split(rf"\n(?=-- [{MARKS}] .*-----)", text)[1:]
    return {MARKS.index(p[3]) + 1: p for p in parts}


def main() -> None:
    # Windows 터미널(cp949)에서 한글·기호가 깨지거나 오류 나지 않게 한다.
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(REPO_ROOT / ".env")

    wanted = [int(a) for a in sys.argv[1:]] or DEFAULT_BLOCKS
    blocks = load_blocks()

    with psycopg.connect(os.environ["KLB_DATABASE_URL"]) as conn:
        conn.read_only = True
        for n in wanted:
            sql = blocks[n]
            print("\n" + sql.splitlines()[0])
            with conn.cursor() as cur:
                cur.execute(sql)
                print(" | ".join(c.name for c in cur.description))
                for row in cur.fetchall():
                    print(" | ".join("" if v is None else str(v) for v in row))


if __name__ == "__main__":
    main()
