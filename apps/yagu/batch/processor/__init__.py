"""야구한줄 2단계 처리 패키지 (묶기·요약·태깅). 수집기(collector)와 분리한다.

DB 접속 설정은 collector.settings를 그대로 쓴다 (DATABASE_URL, YAGU_DB_SCHEMA).
"""

from pathlib import Path

#   apps/yagu/batch/processor/__init__.py → parents[1] = apps/yagu/batch (config/가 있는 곳)
BATCH_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = BATCH_ROOT / "config"
