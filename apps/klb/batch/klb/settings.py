"""환경 변수 읽기 (TECH_SPEC 13장).

로컬에서는 저장소 최상위의 .env 파일을, GitHub Actions에서는 Secrets로 넣은 환경 변수를 읽는다.
이미 설정된 환경 변수가 .env보다 우선한다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from klb import REPO_ROOT

load_dotenv(REPO_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str | None   # klb_batch 역할 접속 문자열 (db/klb/migrations/003)
    user_agent: str            # 야구한줄 UA(COLLECTOR_USER_AGENT)와 따로 둔다 (서비스 이름이 다름)
    timeout: float


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("KLB_DATABASE_URL") or None,
        user_agent=os.getenv("KLB_USER_AGENT") or "klb-briefing-collector/0.1",
        timeout=float(os.getenv("KLB_TIMEOUT") or 15),
    )
