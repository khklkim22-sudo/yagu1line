"""코리안리거 브리핑 배치 패키지 (수집, 이후 매칭·묶기·요약)."""

from pathlib import Path

# 어느 위치에서 실행해도 같은 파일을 찾도록 이 파일 기준으로 경로를 정한다.
#   apps/klb/batch/klb/__init__.py
#   parents[0]=klb  [1]=batch  [2]=klb(apps)  [3]=apps  [4]=저장소 최상위
BATCH_ROOT = Path(__file__).resolve().parents[1]   # klb 배치 폴더 (config/가 있는 곳)
REPO_ROOT = Path(__file__).resolve().parents[4]    # 저장소 최상위 (.env가 있는 곳)
CONFIG_DIR = BATCH_ROOT / "config"
