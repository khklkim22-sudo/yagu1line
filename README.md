# 야구한줄

KBO 야구 뉴스를 언론사 RSS로 모아, 같은 사건 기사를 하나의 '사건 카드'로 묶고 한 줄 요약을 붙여 보여주는 웹 서비스.

- 기획: [docs/PRD.md](docs/PRD.md)
- 기술 설계: [docs/TECH_SPEC.md](docs/TECH_SPEC.md)
- 현재 단계: **1단계 — 수집 기반** (RSS 수집기, DB 마이그레이션, 배치 기록)

## 폴더 구조

| 경로 | 내용 |
| --- | --- |
| `docs/` | 기획·설계 문서, 원본 스키마 |
| `migrations/` | DB 마이그레이션 (번호 순서대로 적용) |
| `config/` | 야구 기사 필터 규칙, URL 정규화 규칙 |
| `collector/` | RSS 수집기 (Python) |
| `tests/` | pytest 단위 테스트 |
| `.github/workflows/` | GitHub Actions 수집 스케줄 |

## 로컬 준비 (Windows PowerShell)

```powershell
py -3.12 -m venv .venv                 # 가상환경 만들기
.\.venv\Scripts\Activate.ps1           # 가상환경 켜기
pip install -r requirements.txt        # 패키지 설치
Copy-Item .env.example .env            # .env 만든 뒤 DATABASE_URL 채우기
```

## DB 마이그레이션

Supabase 대시보드 > SQL Editor에서 `migrations/` 파일을 번호 순서대로 실행한다.

## 주요 명령

```powershell
pytest -v                                         # 단위 테스트
python -m collector inspect <피드URL> [--filter]   # DB 없이 피드 하나 점검
python -m collector run --dry-run                 # DB에 쓰지 않고 수집 결과만 출력
python -m collector run                           # 실제 수집
```

## 자동 수집 (GitHub Actions)

`.github/workflows/collect.yml`이 15분마다 `python -m collector run`을 실행한다.

- 저장소 Settings > Secrets and variables > Actions에 `DATABASE_URL`을 등록해야 한다 (Session pooler 주소, 비밀번호 특수문자는 URL 인코딩).
- Actions 탭 > collect > Run workflow로 수동 실행할 수 있다 (dry_run, feed_id 선택 가능).
- 연속 3회 실패한 피드가 있으면 실행이 실패로 표시되고 GitHub가 메일로 알려 준다.
- 60일 동안 커밋이 없으면 스케줄이 자동으로 꺼지므로 Actions 탭에서 다시 켠다.

## 원칙

- 기사 본문은 수집·저장하지 않는다 (제목, 링크, 발행 시각, RSS description만 처리용으로 저장).
- 비밀값은 `.env`(로컬)와 GitHub Secrets(배치)에만 둔다.
