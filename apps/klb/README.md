# 코리안리거 브리핑 (apps/klb)

해외파 한국 선수에 대한 외신을 선수별로 묶어 한국어 한 줄로 요약하는 서비스.

- 아직 코드가 없다. 0단계(모노레포 전환·newscore 추출)가 끝난 뒤 1단계(수집·선수 매칭·후보 발견)부터 만든다.
- 기획: [docs/klb/PRD.md](../../docs/klb/PRD.md)
- 기술 설계: [docs/klb/TECH_SPEC.md](../../docs/klb/TECH_SPEC.md)
- DB 스키마 원본: [docs/klb/schema.sql](../../docs/klb/schema.sql) → 마이그레이션은 `db/klb/migrations/`에 둔다.

예정 구조

```
apps/klb/
├─ batch/   # 선수 매칭, 후보 발견, 묶기, 요약, 일자별 페이지 (newscore 사용)
└─ web/     # Next.js (공개 화면 + 관리자 화면)
```
