"""야구한줄 RSS 수집기 패키지."""

from pathlib import Path

# 저장소 최상위 폴더와 설정 폴더 (어느 위치에서 실행해도 같은 파일을 찾도록)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
