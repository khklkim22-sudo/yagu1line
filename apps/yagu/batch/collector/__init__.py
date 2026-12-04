"""야구한줄 RSS 수집기 패키지."""

from pathlib import Path

# 어느 위치에서 실행해도 같은 파일을 찾도록 이 파일 기준으로 경로를 정한다.
#   apps/yagu/batch/collector/__init__.py
#   parents[0]=collector  [1]=batch  [2]=yagu  [3]=apps  [4]=저장소 최상위
BATCH_ROOT = Path(__file__).resolve().parents[1]   # 야구한줄 배치 폴더 (config/가 있는 곳)
REPO_ROOT = Path(__file__).resolve().parents[4]    # 저장소 최상위 (.env가 있는 곳)
CONFIG_DIR = BATCH_ROOT / "config"
