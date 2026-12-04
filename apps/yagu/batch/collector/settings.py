"""환경 변수 읽기.

로컬에서는 저장소 최상위의 .env 파일을, GitHub Actions에서는 Secrets로 넣은 환경 변수를 읽는다.
이미 설정된 환경 변수가 .env보다 우선한다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from collector import REPO_ROOT

load_dotenv(REPO_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    db_schema: str            # 야구한줄 테이블이 있는 스키마 (2026-12-04 확인: public)
    user_agent: str
    timeout: float


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL") or None,
        db_schema=os.getenv("YAGU_DB_SCHEMA") or "public",
        user_agent=os.getenv("COLLECTOR_USER_AGENT") or "yagu1line-collector/0.1",
        timeout=float(os.getenv("COLLECTOR_TIMEOUT") or 15),
    )
